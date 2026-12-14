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
from ticket_system.service_operations.services.acknowledgement import (
	queue_created_email,
	send_details_request,
	send_resolution_request,
)
from ticket_system.service_operations.services.sla import (
	PAUSE_STATUSES,
	ServiceSLAEngine,
	freeze_response_pause,
	sync_sla_pause,
	update_ticket_sla_status,
)
from ticket_system.service_operations.services.workflow import (
	assign_initial_group,
	assign_l1_queue,
	can_manage_ticket,
	email_acceptance,
	email_group,
	group_manager,
	guard_assignment,
	locked_assignment,
	notify_managers,
	place_on_group_manager,
	require_manager,
)


VALID_TRANSITIONS = {
	None: {"New", "Open"},
	"": {"New", "Open"},
	"New": {"Open", "Assigned", "Pending", "Awaiting Customer", "Cancelled", "New"},
	"Open": {"Assigned", "Remote Support", "Onsite Required", "Pending", "Awaiting Customer", "Cancelled", "Open"},
	"Acknowledged": {"Open", "Assigned", "Remote Support", "Onsite Required", "Pending", "Awaiting Customer", "Cancelled", "Acknowledged"},
	"Assigned": {"Remote Support", "Scheduled", "Work In Progress", "Pending", "Awaiting Customer", "Cancelled", "Assigned"},
	"Remote Support": {"Remote Resolved", "Onsite Required", "Awaiting Customer", "Cancelled", "Remote Support"},
	"Remote Resolved": {"Resolved", "Onsite Required", "Remote Resolved"},
	"Onsite Required": {"Scheduled", "Assigned", "Cancelled", "Onsite Required"},
	"Scheduled": {"Work In Progress", "Awaiting Parts", "Awaiting Customer", "Resolved", "Cancelled", "Scheduled"},
	"Pending": {"Assigned", "Work In Progress", "Awaiting Customer", "Awaiting Parts", "Resolved", "Cancelled", "Pending"},
	"Awaiting Customer": {"Assigned", "Remote Support", "Work In Progress", "Pending", "Awaiting Parts", "Resolved", "Cancelled", "Awaiting Customer"},
	"Awaiting Parts": {"Scheduled", "Work In Progress", "Pending", "Awaiting Customer", "Resolved", "Cancelled", "Awaiting Parts"},
	"Work In Progress": {"Awaiting Customer", "Awaiting Parts", "Resolved", "Cancelled", "Work In Progress"},
	"Resolved": {"Closed", "Reopen Requested", "Resolved"},
	"Reopen Requested": {"Work In Progress", "Resolved", "Cancelled", "Reopen Requested"},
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
		queue_created_email(self)
		if self.assignment_group:
			email_group(self, "Assigned to your group")

	def on_update(self):
		previous = self.get_doc_before_save()
		if not previous or previous.status == self.status:
			return
		if self.status in PAUSE_STATUSES:
			reason = str(self.hold_reason or "").strip()
			if reason:
				# This note is part of the hold save. Skip the comment hook that would save the ticket again.
				frappe.flags.in_pause_refresh = True
				try:
					self.add_comment("Comment", f"Hold ({self.status}): {reason}")
				finally:
					frappe.flags.in_pause_refresh = False
		if self.status == "Resolved" and self.resolution_decision != "Approved":
			send_resolution_request(self)
		if previous.status == "Reopen Requested" and self.status == "Work In Progress":
			email_group(self, "Reopened and assigned to your group")

	def validate(self):
		self._validate_customer()
		self._validate_project()
		self._populate_from_equipment()
		self._apply_request_type_defaults()
		assign_initial_group(self)
		self._sync_information_status()
		self._guard_reopen_to_work()
		guard_assignment(self)
		self._keep_handover_history()
		self._validate_status_transition()
		self._reject_ungated_cancel()
		self._validate_close()
		sync_sla_pause(self)
		self._guard_acknowledged_at()
		self._set_itsm_timestamps()
		freeze_response_pause(self)
		apply_ticket_priority(self)
		if not self.coverage_source:
			self.evaluate_coverage(add_comment=False)
		self.calculate_sla()
		update_ticket_sla_status(self)
		self._require_hold_reason()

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

	def _guard_acknowledged_at(self):
		"""Only the sent confirmation mail may set this time."""
		if frappe.flags.get("in_ticket_ack"):
			return
		if self.is_new():
			self.acknowledged_at = None
			return
		previous = self.get_doc_before_save()
		if previous:
			self.acknowledged_at = previous.get("acknowledged_at")

	def _set_itsm_timestamps(self):
		now = now_datetime()
		previous = self.get_doc_before_save() if not self.is_new() else None
		if (
			previous
			and previous.status == "Open"
			and self.status != "Open"
			and not self.first_response_datetime
		):
			self.first_response_datetime = now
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

	def _sync_information_status(self):
		missing = not (self.customer and str(self.contact_email or "").strip())
		self.information_status = "Missing" if missing else "Complete"
		if self.information_status == "Complete" or self.details_decision:
			return
		if self.status in {"Work In Progress", "Resolved"}:
			frappe.throw(
				"Customer or contact email is missing. Choose Await customer or Escalate before continuing."
			)

	def _require_hold_reason(self):
		"""Each entry into a pause status needs a written reason, kept on the timeline."""
		if self.status not in PAUSE_STATUSES:
			return
		old = self.get_doc_before_save()
		old_status = old.status if old else None
		if old_status == self.status:
			return
		reason = str(self.hold_reason or "").strip()
		if not reason:
			frappe.throw("Add the reason this ticket is on hold.")
		self.hold_reason = reason

	def _validate_status_transition(self):
		if self.is_new():
			return
		old = self.get_doc_before_save()
		if not old or old.status == self.status:
			return
		if self.status in VALID_TRANSITIONS.get(old.status, set()):
			return
		if self.flags.get("from_details_decision") and self.status == "Awaiting Customer" and old.status not in {"Closed", "Cancelled"}:
			return
		frappe.throw(f"Invalid Service Ticket status transition: {old.status} to {self.status}.")

	def _reject_ungated_cancel(self):
		if self.status != "Cancelled" or self.flags.get("from_cancellation_approval"):
			return
		old = self.get_doc_before_save()
		if self.is_new() or (old and old.status != "Cancelled"):
			frappe.throw("Cancellation needs a message and manager approval. Use Request cancellation.")

	def _guard_reopen_to_work(self):
		old = self.get_doc_before_save()
		if not old or old.status != "Reopen Requested" or self.status != "Work In Progress":
			return
		if not (self.flags.get("from_reopen_decision") or can_manage_ticket(self)):
			frappe.throw("A supporter must mark the reopen valid before the ticket returns to work.", frappe.PermissionError)
		assign_l1_queue(self)

	def _validate_close(self):
		if self.status != "Closed":
			return
		old = self.get_doc_before_save()
		if old and old.status == "Closed":
			return
		if self.resolution_decision != "Approved":
			frappe.throw("The customer must approve the resolution before the ticket can be closed.")
		self._assert_ready_to_close()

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
		if result["response_due"] < reported:
			frappe.throw("SLA deadlines must not precede ticket creation.")
		self.response_due = result["response_due"]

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

	def _assert_ready_to_close(self):
		if self.name and frappe.db.exists(
			"Service Job", {"service_ticket": self.name, "status": ["not in", ["Completed", "Cancelled"]]}
		):
			frappe.throw("Cannot close ticket while open Service Jobs exist.")

	@frappe.whitelist()
	def close_ticket(self):
		if self.status != "Resolved":
			frappe.throw("Only resolved tickets can be closed.")
		if self.resolution_decision != "Approved":
			frappe.throw("The customer must approve the resolution before the ticket can be closed.")
		if not self.resolution:
			frappe.throw("Resolution is required before closing a ticket.")
		self._assert_ready_to_close()
		self.closed_datetime = now_datetime()
		self.closed_by = frappe.session.user
		self.status = "Closed"
		self.add_comment("Comment", "Ticket Closed")
		self.save(ignore_permissions=bool(self.flags.get("portal_gate")))
		return self.name

	@frappe.whitelist()
	def accept_ticket(self):
		if self.status in {"Closed", "Cancelled"}:
			frappe.throw("This ticket can no longer be accepted.")
		db_assigned, db_accepted = locked_assignment(self)
		manager = group_manager(self.assignment_group)
		if db_accepted or (db_assigned and db_assigned != manager):
			frappe.throw(
				"This ticket has been accepted and cannot be taken by someone else.",
				frappe.PermissionError,
			)
		self.assigned_to = frappe.session.user
		self.accepted_by = frappe.session.user
		self.flags.accepting_ticket = True
		self.save()
		email_acceptance(self)
		return self.name

	@frappe.whitelist()
	def assign_to_member(self, user=None):
		manager = group_manager(self.assignment_group)
		if not manager or manager != frappe.session.user:
			frappe.throw("Only the desk manager can assign this ticket to a member.", frappe.PermissionError)
		user = str(user or "").strip()
		if not user:
			frappe.throw("Choose a member of this help desk.")
		self.assigned_to = user
		self.save()
		return self.name

	def _next_escalation_group(self):
		if self.status in {"Closed", "Cancelled"}:
			frappe.throw("This ticket can no longer be escalated.")
		if not self.assignment_group:
			frappe.throw("Set an assignment group before escalating.")
		next_group = frappe.db.get_value("ITSM Assignment Group", self.assignment_group, "escalate_to")
		if not next_group:
			frappe.throw("No upper group is configured for this assignment group.")
		if next_group == self.assignment_group:
			frappe.throw("The next group must be a different assignment group.")
		return next_group

	def _keep_handover_history(self):
		"""Handover rows are written only while escalating. A later save cannot change them."""
		pending = self.flags.get("pending_handover")
		if pending:
			self._load_saved_handovers()
			self.append(
				"desk_handovers",
				{
					"user": frappe.session.user,
					"help_desk": pending.leaving,
					"work_done": pending.work_done,
					"findings": pending.findings,
					"handed_to": pending.next_group,
					"recorded_at": now_datetime(),
				},
			)
			stored_level = 0
			if self.name:
				stored_level = int(frappe.db.get_value("Service Ticket", self.name, "escalation_level") or 0)
			level = stored_level + 1
			self.escalation_reason = pending.findings
			self.escalation_requested_by = frappe.session.user
			self.escalation_requested_at = now_datetime()
			self.escalation_state = "Approved"
			self.escalation_level = level
			self.escalated_at = now_datetime()
			return
		if self.is_new():
			return
		previous = self.get_doc_before_save()
		rows = list(previous.get("desk_handovers") or []) if previous else []
		self.set("desk_handovers", [])
		for row in rows:
			self.append(
				"desk_handovers",
				{
					"name": row.name,
					"user": row.user,
					"help_desk": row.help_desk,
					"work_done": row.work_done,
					"findings": row.findings,
					"handed_to": row.handed_to,
					"recorded_at": row.recorded_at,
				},
			)
		for fieldname in (
			"escalation_state",
			"escalation_reason",
			"escalation_requested_by",
			"escalation_requested_at",
			"escalation_level",
			"escalated_at",
		):
			self.set(fieldname, previous.get(fieldname) if previous else None)

	def _load_saved_handovers(self):
		self.set("desk_handovers", [])
		if not self.name:
			return
		rows = frappe.get_all(
			"Ticket Desk Handover",
			filters={"parent": self.name, "parenttype": "Service Ticket", "parentfield": "desk_handovers"},
			fields=["name", "user", "help_desk", "work_done", "findings", "handed_to", "recorded_at"],
			order_by="idx asc",
		)
		for row in rows:
			self.append("desk_handovers", row)

	def _move_to_next_desk(self, work_done, findings):
		"""Release this desk and let the next desk's manager hold the ticket."""
		work_done = str(work_done or "").strip()
		findings = str(findings or "").strip()
		if not work_done:
			frappe.throw("Add the work done on this ticket before escalating.")
		if not findings:
			frappe.throw("Add the findings for the next help desk.")
		leaving = self.assignment_group
		next_group = self._next_escalation_group()
		self.flags.pending_handover = frappe._dict(
			work_done=work_done,
			findings=findings,
			leaving=leaving,
			next_group=next_group,
		)
		self.assignment_group = next_group
		place_on_group_manager(self)
		self.save()
		email_group(self, "Escalated to your group", work_done=work_done, findings=findings)
		return self.name

	@frappe.whitelist()
	def request_escalation(self, work_done=None, findings=None):
		if self.escalation_state == "Pending Approval":
			frappe.throw("An escalation is already waiting for manager approval.")
		if self.assigned_to != frappe.session.user:
			frappe.throw("Only the person who has this ticket can escalate it.", frappe.PermissionError)
		self.details_decision = self.details_decision or ("Escalate" if self.information_status == "Missing" else self.details_decision)
		return self._move_to_next_desk(work_done, findings)

	@frappe.whitelist()
	def approve_escalation(self):
		require_manager(self)
		if self.escalation_state != "Pending Approval":
			frappe.throw("There is no escalation waiting for approval.")
		reason = str(self.escalation_reason or "").strip()
		return self._move_to_next_desk(reason, reason)

	@frappe.whitelist()
	def reject_escalation(self):
		require_manager(self)
		if self.escalation_state != "Pending Approval":
			frappe.throw("There is no escalation waiting for approval.")
		self.escalation_state = "Rejected"
		self.add_comment("Comment", "Escalation rejected.")
		self.save()
		return self.name

	@frappe.whitelist()
	def request_cancellation(self, reason=None):
		reason = str(reason or "").strip()
		if not reason:
			frappe.throw("Add a message explaining why this ticket is being cancelled.")
		if self.status in {"Closed", "Cancelled", "Resolved"}:
			frappe.throw("This ticket can no longer be cancelled.")
		if self.cancellation_state == "Pending Approval":
			frappe.throw("A cancellation is already waiting for manager approval.")
		self.cancellation_reason = reason
		self.cancellation_state = "Pending Approval"
		self.cancellation_requested_by = frappe.session.user
		self.add_comment("Comment", f"Cancellation requested: {reason}")
		self.save(ignore_permissions=bool(self.flags.get("portal_gate")))
		notify_managers(self, f"Cancellation waiting on {self.name}", reason)
		return self.name

	@frappe.whitelist()
	def approve_cancellation(self):
		require_manager(self)
		if self.cancellation_state != "Pending Approval":
			frappe.throw("There is no cancellation waiting for approval.")
		self.flags.from_cancellation_approval = True
		self.cancellation_state = "Approved"
		self.status = "Cancelled"
		self.add_comment("Comment", f"Cancellation approved: {self.cancellation_reason}")
		self.save()
		return self.name

	@frappe.whitelist()
	def reject_cancellation(self):
		require_manager(self)
		if self.cancellation_state != "Pending Approval":
			frappe.throw("There is no cancellation waiting for approval.")
		self.cancellation_state = "Rejected"
		self.add_comment("Comment", "Cancellation rejected.")
		self.save()
		return self.name

	@frappe.whitelist()
	def decide_resolution(self, decision=None, reason=None):
		if self.status != "Resolved":
			frappe.throw("Only a resolved ticket can be approved or rejected.")
		decision = str(decision or "").strip()
		if decision == "Approved":
			self._assert_ready_to_close()
			self.resolution_decision = "Approved"
			self.resolution_decision_reason = None
			self.closed_datetime = now_datetime()
			self.closed_by = frappe.session.user
			self.status = "Closed"
			self.add_comment("Comment", "Customer approved the resolution.")
			self.add_comment("Comment", "Ticket Closed")
			self.save(ignore_permissions=bool(self.flags.get("portal_gate")))
			return self.name
		if decision != "Rejected":
			frappe.throw("Choose approve or reject.")
		reason = str(reason or "").strip()
		if not reason:
			frappe.throw("Add a message explaining why the resolution is rejected.")
		self.resolution_decision = "Rejected"
		self.resolution_decision_reason = reason
		self.reopen_request_reason = reason
		self.status = "Reopen Requested"
		self.add_comment("Comment", f"Customer rejected the resolution: {reason}")
		self.save(ignore_permissions=bool(self.flags.get("portal_gate")))
		return self.name

	@frappe.whitelist()
	def await_customer_details(self, reason=None):
		if self.information_status != "Missing":
			frappe.throw("Customer details are already complete.")
		if self.status in {"Closed", "Cancelled", "Resolved"}:
			frappe.throw("This ticket can no longer wait for customer details.")
		reason = str(reason or "").strip()
		if not reason:
			frappe.throw("Add the reason this ticket is on hold.")
		self.details_decision = "Await Customer"
		self.hold_reason = reason
		self.flags.from_details_decision = True
		self.status = "Awaiting Customer"
		send_details_request(self)
		self.save()
		return self.name

	@frappe.whitelist()
	def escalate_missing_details(self, work_done=None, findings=None):
		if self.information_status != "Missing":
			frappe.throw("Customer details are already complete.")
		self.details_decision = "Escalate"
		self.save()
		return self.request_escalation(work_done, findings)

	def request_reopen(self, reason=None, ignore_permissions=False):
		if self.status == "Closed":
			frappe.throw("A closed ticket stays closed.")
		if self.status != "Resolved":
			return self.name
		self.reopen_request_reason = str(reason or "").strip() or "Customer asked to reopen this ticket."
		self.status = "Reopen Requested"
		self.add_comment("Comment", f"Reopen requested on {self.name}: {self.reopen_request_reason}")
		self.save(ignore_permissions=ignore_permissions)
		return self.name

	@frappe.whitelist()
	def mark_reopen_valid(self):
		require_manager(self)
		if self.status != "Reopen Requested":
			frappe.throw("This ticket is not waiting for a reopen decision.")
		self.flags.from_reopen_decision = True
		self.status = "Work In Progress"
		self.add_comment("Comment", "Reopen marked valid. Ticket returned to L1.")
		self.save()
		return self.name

	@frappe.whitelist()
	def mark_reopen_invalid(self):
		require_manager(self)
		if self.status != "Reopen Requested":
			frappe.throw("This ticket is not waiting for a reopen decision.")
		self.status = "Resolved"
		self.add_comment("Comment", "Reopen marked not valid. Ticket stays resolved.")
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
