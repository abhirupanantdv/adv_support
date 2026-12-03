from __future__ import annotations

import frappe
from frappe.model.document import Document
from frappe.utils import get_datetime, now_datetime

from ticket_system.service_contracts.services.entitlement import ServiceEntitlementEngine
from ticket_system.itsm.services.priority import apply_ticket_priority
from ticket_system.itsm.services.problem import get_recurring_incident_suggestion
from ticket_system.service_operations.services.email import (
	append_email_reply_to_ticket,
	classify_ticket_user,
	find_existing_ticket_for_email,
	prepare_ticket_from_email,
)
from ticket_system.service_operations.services.sla import ServiceSLAEngine, update_ticket_sla_status


VALID_TRANSITIONS = {
	None: {"New", "Open"},
	"": {"New", "Open"},
	"New": {"Open", "Acknowledged", "Assigned", "Pending", "Cancelled", "New"},
	"Open": {"Acknowledged", "Assigned", "Remote Support", "Onsite Required", "Pending", "Awaiting Customer", "Cancelled", "Open"},
	"Acknowledged": {"Assigned", "In Progress", "Remote Support", "Onsite Required", "Pending", "Cancelled", "Acknowledged"},
	"Assigned": {"Remote Support", "Scheduled", "In Progress", "Work In Progress", "Pending", "Awaiting Customer", "Cancelled", "Assigned"},
	"Remote Support": {"Remote Resolved", "Onsite Required", "Awaiting Customer", "Cancelled", "Remote Support"},
	"Remote Resolved": {"Resolved", "Onsite Required", "Remote Resolved"},
	"Onsite Required": {"Scheduled", "Assigned", "Cancelled", "Onsite Required"},
	"Scheduled": {"In Progress", "Work In Progress", "Awaiting Parts", "Awaiting Customer", "Resolved", "Cancelled", "Scheduled"},
	"In Progress": {"Pending", "Awaiting Customer", "Awaiting Parts", "Resolved", "Cancelled", "In Progress"},
	"Pending": {"Assigned", "In Progress", "Work In Progress", "Resolved", "Cancelled", "Pending"},
	"Awaiting Customer": {"Assigned", "Remote Support", "Work In Progress", "Resolved", "Cancelled", "Awaiting Customer"},
	"Awaiting Parts": {"Scheduled", "Work In Progress", "Resolved", "Cancelled", "Awaiting Parts"},
	"Work In Progress": {"Awaiting Customer", "Awaiting Parts", "Resolved", "Cancelled", "Work In Progress"},
	"Resolved": {"Closed", "Work In Progress", "Resolved"},
	"Closed": {"Closed"},
	"Cancelled": {"Cancelled"},
}

COVERAGE_FIELDS = (
	"labour_covered",
	"parts_covered",
	"travel_covered",
	"callout_covered",
	"accommodation_covered",
	"food_covered",
	"airfare_covered",
	"installation_covered",
	"remote_support_covered",
)


class ServiceTicket(Document):
	def before_insert(self):
		if self._looks_like_email_ticket():
			prepare_ticket_from_email(self)
			self.reply_to_ticket = self.reply_to_ticket or find_existing_ticket_for_email(self)
		default_type = frappe.db.get_single_value("IT Service Settings", "default_email_ticket_type")
		default_priority = frappe.db.get_single_value("IT Service Settings", "default_email_ticket_priority")
		self.ticket_type = self.ticket_type or default_type or "General Support"
		self.priority = self.priority or default_priority or "Medium"
		self.reported_datetime = self.reported_datetime or now_datetime()
		classify_ticket_user(self)

	def after_insert(self):
		if self.reply_to_ticket:
			append_email_reply_to_ticket(self, self.reply_to_ticket)
			frappe.db.set_value(self.doctype, self.name, {"status": "Cancelled", "email_reply_processed": 1}, update_modified=False)
			return
		self.add_comment("Comment", "Ticket Created")

	def validate(self):
		self._validate_customer()
		self._validate_project()
		self._populate_from_equipment()
		self._validate_status_transition()
		self._set_itsm_timestamps()
		self._apply_request_type_defaults()
		apply_ticket_priority(self)
		if not self.coverage_source:
			self.evaluate_coverage(add_comment=False)
		self.calculate_sla()
		update_ticket_sla_status(self)

	def _validate_customer(self):
		if not self.customer and self._looks_like_email_ticket():
			prepare_ticket_from_email(self)
		if self.customer and self.customer_equipment:
			equipment_customer = frappe.db.get_value("Customer Equipment", self.customer_equipment, "customer")
			if equipment_customer and equipment_customer != self.customer:
				frappe.throw("Customer Equipment must belong to the ticket customer.")

	def _validate_project(self):
		if not self.get("project") or not frappe.db.exists("DocType", "Project"):
			return
		if not frappe.db.exists("Project", self.project):
			frappe.throw("Project must be an existing Project.")
		project_customer = str(frappe.db.get_value("Project", self.project, "customer") or "").strip()
		if self.customer and project_customer and project_customer != self.customer:
			frappe.throw("Project must belong to the ticket customer.")

	def _looks_like_email_ticket(self):
		return bool(
			self.get("sender")
			or self.get("email_sender")
			or self.contact_email
			or self.source == "Email"
			or self.detection_source == "Email"
		)

	def _populate_from_equipment(self):
		if not self.customer_equipment:
			return
		equipment = frappe.get_cached_doc("Customer Equipment", self.customer_equipment)
		if not self.customer:
			self.customer = equipment.customer
		self.customer_site = self.customer_site or equipment.customer_site
		self.item_code = self.item_code or equipment.item_code
		self.item_name = self.item_name or equipment.item_name
		self.serial_no = self.serial_no or equipment.serial_no
		self.asset = self.asset or equipment.asset
		self.warranty_active = equipment.warranty_status == "Under Warranty"
		self.service_contract = self.service_contract or equipment.service_contract

	def _set_itsm_timestamps(self):
		now = now_datetime()
		if self.status in {"Acknowledged", "Assigned", "In Progress", "Work In Progress"} and not self.acknowledged_at:
			self.acknowledged_at = now
		if self.acknowledged_at and not self.first_response_datetime:
			self.first_response_datetime = self.acknowledged_at
		if self.status == "Resolved":
			self.resolution_datetime = self.resolution_datetime or self.resolved_datetime or now
			self.resolved_datetime = self.resolved_datetime or self.resolution_datetime
		if self.status == "Closed":
			self.closed_datetime = self.closed_datetime or now

	def _apply_request_type_defaults(self):
		if self.ticket_type != "Service Request" or not self.service_request_type:
			return
		request_type = frappe.get_cached_doc("Service Request Type", self.service_request_type)
		self.assignment_group = self.assignment_group or request_type.default_assignment_group
		self.priority = self.priority or request_type.default_priority
		self.affected_service = self.affected_service or request_type.service_catalog_item

	def _validate_status_transition(self):
		if self.is_new():
			return
		old = self.get_doc_before_save()
		if not old or old.status == self.status:
			return
		if self.status not in VALID_TRANSITIONS.get(old.status, set()):
			frappe.throw(f"Invalid Service Ticket status transition: {old.status} to {self.status}.")

	def evaluate_coverage(self, add_comment=True):
		old = self._coverage_snapshot()
		result = ServiceEntitlementEngine(
			{
				"customer": self.customer,
				"customer_equipment": self.customer_equipment,
				"service_type": self.ticket_type,
				"service_date": self.reported_datetime,
				"customer_site": self.customer_site,
			}
		).evaluate()
		self.coverage_source = result.get("coverage_source")
		self.coverage_document = result.get("coverage_document")
		self.service_contract = result.get("coverage_document") if result.get("coverage_source") == "AMC" else self.service_contract
		self.rental_contract = result.get("coverage_document") if result.get("coverage_source") == "Rental Contract" else None
		for field in COVERAGE_FIELDS:
			self.set(field, result.get(field, 0))
		self.coverage_status = "Covered" if all(self.get(f) for f in ("labour_covered", "parts_covered")) else ("Partial" if any(self.get(f) for f in COVERAGE_FIELDS) else "Not Covered")
		if add_comment and old != self._coverage_snapshot():
			self.add_comment("Comment", f"Coverage re-evaluated from {old} to {self._coverage_snapshot()}")

	def calculate_sla(self):
		result = ServiceSLAEngine(self).calculate()
		reported = get_datetime(self.reported_datetime)
		if result["response_due"] < reported or result["resolution_due"] < reported:
			frappe.throw("SLA deadlines must not precede ticket creation.")
		self.response_due = result["response_due"]
		self.resolution_due = result["resolution_due"]

	def _coverage_snapshot(self):
		return {field: self.get(field) for field in ("coverage_source", "coverage_document", *COVERAGE_FIELDS)}

	@frappe.whitelist()
	def reevaluate_coverage(self):
		if not set(frappe.get_roles()).intersection({"Service Manager", "Service Contract Manager", "System Manager"}):
			frappe.throw("Only Service Manager or Service Contract Manager can re-evaluate coverage.", frappe.PermissionError)
		self.evaluate_coverage(add_comment=True)
		self.save()
		return self

	@frappe.whitelist()
	def create_service_job(self, job_type=None):
		if not self.customer:
			frappe.throw("Service Job requires a Customer. Set Customer on this ticket first.")
		job = frappe.new_doc("Service Job")
		job.service_ticket = self.name
		job.customer = self.customer
		job.customer_site = self.customer_site
		job.customer_equipment = self.customer_equipment
		job.item_code = self.item_code
		job.serial_no = self.serial_no
		job.asset = self.asset
		job.job_type = job_type or ("Remote Support" if self.ticket_type == "Remote Support" else "Onsite Support")
		job.service_category = self.service_category
		job.service_team = self.routing_service_team
		job.priority = self.priority
		for field in COVERAGE_FIELDS + ("coverage_source", "coverage_document", "coverage_status", "service_contract", "rental_contract"):
			job.set(field, self.get(field))
		job.insert()
		self.status = "Scheduled" if job.job_type != "Remote Support" else "Remote Support"
		self.add_comment("Comment", f"Service Job created: {job.name}")
		self.save()
		return job.name

	@frappe.whitelist()
	def close_ticket(self):
		if self.status != "Resolved":
			frappe.throw("Only resolved tickets can be closed.")
		if not self.resolution:
			frappe.throw("Resolution is required before closing a ticket.")
		open_jobs = frappe.db.count("Service Job", {"service_ticket": self.name, "status": ["not in", ["Completed", "Cancelled"]]})
		if open_jobs:
			frappe.throw("Cannot close ticket while open Service Jobs exist.")
		self.closed_datetime = now_datetime()
		self.closed_by = frappe.session.user
		self.status = "Closed"
		self.add_comment("Comment", "Ticket Closed")
		self.save()
		return self.name

	@frappe.whitelist()
	def declare_major_incident(self, title=None):
		major_incident = frappe.new_doc("Major Incident")
		major_incident.title = title or self.subject
		major_incident.company = frappe.defaults.get_user_default("Company")
		major_incident.priority = self.priority
		major_incident.affected_service = self.affected_service
		major_incident.primary_configuration_item = self.configuration_item
		major_incident.business_impact = self.customer_complaint or self.description
		major_incident.append(
			"linked_tickets",
			{
				"service_ticket": self.name,
				"customer": self.customer,
				"site": self.customer_site,
				"configuration_item": self.configuration_item,
				"status": self.status,
			},
		)
		major_incident.insert()
		self.major_incident = 1
		self.major_incident_reference = major_incident.name
		self.save()
		return major_incident.name

	@frappe.whitelist()
	def create_problem(self):
		problem = frappe.new_doc("ITSM Problem")
		problem.title = self.subject
		problem.company = frappe.defaults.get_user_default("Company")
		problem.priority = self.priority
		problem.category = self.incident_category or self.service_category
		problem.subcategory = self.incident_subcategory
		problem.affected_service = self.affected_service
		problem.configuration_item = self.configuration_item
		problem.description = self.description
		problem.business_impact = self.customer_complaint
		problem.symptoms = self.description
		problem.append(
			"incidents",
			{
				"service_ticket": self.name,
				"incident_date": self.reported_datetime,
				"priority": self.priority,
				"customer": self.customer,
				"configuration_item": self.configuration_item,
				"relationship_type": "Related",
			},
		)
		problem.insert()
		self.problem = problem.name
		self.save()
		return problem.name

	@frappe.whitelist()
	def create_knowledge_article(self):
		article = frappe.new_doc("ITSM Knowledge Article")
		article.title = self.subject
		article.category = self.incident_category or self.service_category
		article.service = self.affected_service
		article.summary = self.customer_complaint
		article.symptoms = self.description
		article.cause = self.root_cause_summary
		article.resolution = self.resolution
		article.content = self.resolution
		article.source_incident = self.name
		article.insert()
		return article.name

	@frappe.whitelist()
	def get_recurring_incident_suggestion(self):
		return get_recurring_incident_suggestion(self)
