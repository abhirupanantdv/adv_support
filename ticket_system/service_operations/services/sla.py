from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import frappe
from frappe.utils import add_to_date, get_datetime, now_datetime


PRIORITY_FALLBACKS = {
	"Critical": (60, 240),
	"High": (120, 480),
	"Medium": (240, 1440),
	"Low": (480, 2880),
}


@dataclass
class SLAResult:
	response_due: Any
	resolution_due: Any
	response_minutes: int
	resolution_minutes: int

	def as_dict(self):
		return {
			"response_due": self.response_due,
			"resolution_due": self.resolution_due,
			"response_minutes": self.response_minutes,
			"resolution_minutes": self.resolution_minutes,
		}


class ServiceSLAEngine:
	def __init__(self, ticket):
		self.ticket = ticket
		self.priority = ticket.priority or "Medium"

	def calculate(self) -> dict[str, Any]:
		reported = get_datetime(self.ticket.reported_datetime) if self.ticket.reported_datetime else now_datetime()
		response_minutes, resolution_minutes = self._minutes()
		pause = total_pause_minutes(self.ticket)
		response_extra = response_pause_minutes(self.ticket)
		return SLAResult(
			response_due=add_to_date(reported, minutes=response_minutes + response_extra),
			resolution_due=add_to_date(reported, minutes=resolution_minutes + pause),
			response_minutes=response_minutes,
			resolution_minutes=resolution_minutes,
		).as_dict()

	def _minutes(self) -> tuple[int, int]:
		matrix_minutes = self._matrix_minutes()
		contract_minutes = self._contract_minutes()
		plan_minutes = self._plan_minutes()
		settings_minutes = self._settings_minutes()
		return contract_minutes or plan_minutes or settings_minutes or matrix_minutes or PRIORITY_FALLBACKS.get(self.priority, PRIORITY_FALLBACKS["Medium"])

	def _matrix_minutes(self):
		if not getattr(self.ticket, "impact", None) or not getattr(self.ticket, "urgency", None):
			return None
		if not frappe.db.exists("DocType", "ITSM Priority Matrix"):
			return None
		row = frappe.db.get_value(
			"ITSM Priority Matrix",
			{"impact": self.ticket.impact, "urgency": self.ticket.urgency, "active": 1},
			["response_minutes", "resolution_minutes"],
			as_dict=True,
		)
		if row and row.response_minutes and row.resolution_minutes:
			return int(row.response_minutes), int(row.resolution_minutes)
		return None

	def _contract_minutes(self):
		if not self.ticket.service_contract:
			return None
		contract = frappe.get_cached_doc("Service Contract", self.ticket.service_contract)
		if not getattr(contract, "override_sla_rules", None):
			return None
		return self._read_priority_fields(contract)

	def _plan_minutes(self):
		plan_name = None
		if self.ticket.service_contract:
			plan_name = frappe.db.get_value("Service Contract", self.ticket.service_contract, "service_plan")
		if not plan_name and self.ticket.customer_equipment:
			plan_name = frappe.db.get_value("Customer Equipment", self.ticket.customer_equipment, "service_plan")
		if not plan_name:
			return None
		return self._read_priority_fields(frappe.get_cached_doc("Service Plan", plan_name))

	def _settings_minutes(self):
		settings = frappe.get_single("IT Service Settings")
		return self._read_priority_fields(settings, response_prefix="default_response_minutes", resolution_prefix="default_resolution_minutes")

	def _read_priority_fields(self, doc, response_prefix="response_time", resolution_prefix="resolution_time"):
		key = (self.priority or "Medium").lower()
		response = getattr(doc, f"{response_prefix}_{key}", None)
		resolution = getattr(doc, f"{resolution_prefix}_{key}", None)
		response = _duration_to_minutes(response)
		resolution = _duration_to_minutes(resolution)
		if response and resolution:
			return int(response), int(resolution)
		if response:
			return int(response), PRIORITY_FALLBACKS[self.priority][1]
		return None


def _duration_to_minutes(value):
	if not value:
		return 0
	try:
		value = float(value)
	except (TypeError, ValueError):
		return 0
	# Frappe Duration stores seconds. Explicit settings fields store minutes.
	if value > 24 * 60:
		return value / 60
	return value


PAUSE_STATUSES = {"Pending", "Awaiting Customer", "Awaiting Parts"}


def sync_sla_pause(ticket) -> None:
	"""Open a pause in a waiting status, and add the minutes once when that wait ends."""
	now = now_datetime()
	if ticket.status in PAUSE_STATUSES:
		if not ticket.sla_pause_started_at:
			ticket.sla_pause_started_at = now
		return
	if not ticket.sla_pause_started_at:
		return
	start = get_datetime(ticket.sla_pause_started_at)
	minutes = max(0, int((now - start).total_seconds() // 60))
	ticket.paused_sla_minutes = int(ticket.paused_sla_minutes or 0) + minutes
	ticket.sla_pause_started_at = None


def open_pause_minutes(ticket, now=None) -> int:
	if ticket.status not in PAUSE_STATUSES or not ticket.sla_pause_started_at:
		return 0
	now = get_datetime(now or now_datetime())
	start = get_datetime(ticket.sla_pause_started_at)
	return max(0, int((now - start).total_seconds() // 60))


def total_pause_minutes(ticket, now=None) -> int:
	return int(ticket.paused_sla_minutes or 0) + open_pause_minutes(ticket, now)


def freeze_response_pause(ticket) -> None:
	"""Keep the response clock's pause at the amount accumulated when the first response was stamped."""
	if not ticket.first_response_datetime or ticket.response_pause_frozen:
		return
	previous = ticket.get_doc_before_save() if not ticket.is_new() else None
	if previous and previous.get("first_response_datetime"):
		ticket.response_pause_minutes = int(ticket.response_pause_minutes or 0)
		ticket.response_pause_frozen = 1
		return
	ticket.response_pause_minutes = total_pause_minutes(ticket)
	ticket.response_pause_frozen = 1


def response_pause_minutes(ticket) -> int:
	if ticket.first_response_datetime and ticket.response_pause_frozen:
		return int(ticket.response_pause_minutes or 0)
	return total_pause_minutes(ticket)


def refresh_open_pause(doc, method=None):
	"""A comment during a wait refreshes the running pause total on the next save."""
	if frappe.flags.get("in_pause_refresh"):
		return
	if doc.reference_doctype != "Service Ticket" or not doc.reference_name:
		return
	if not frappe.db.exists("Service Ticket", doc.reference_name):
		return
	status = frappe.db.get_value("Service Ticket", doc.reference_name, "status")
	if status not in PAUSE_STATUSES:
		return
	frappe.flags.in_pause_refresh = True
	try:
		ticket = frappe.get_doc("Service Ticket", doc.reference_name)
		ticket.save(ignore_permissions=True)
	finally:
		frappe.flags.in_pause_refresh = False


def update_ticket_sla_status(ticket):
	now = now_datetime()
	first_response = get_datetime(ticket.first_response_datetime) if ticket.first_response_datetime else None
	response_due = get_datetime(ticket.response_due) if ticket.response_due else None
	resolution = get_datetime(ticket.resolution_datetime) if ticket.resolution_datetime else None
	resolution_due = get_datetime(ticket.resolution_due) if ticket.resolution_due else None

	if first_response and response_due:
		ticket.response_sla_status = "Met" if first_response <= response_due else "Breached"
		ticket.actual_response_minutes = _elapsed_minutes(ticket.reported_datetime, first_response)
	elif response_due and now > response_due:
		ticket.response_sla_status = "Breached"
	elif response_due:
		ticket.response_sla_status = _progress_status(ticket.reported_datetime, response_due, now)

	if resolution and resolution_due:
		ticket.resolution_sla_status = "Met" if resolution <= resolution_due else "Breached"
		ticket.actual_resolution_minutes = max(
			0,
			_elapsed_minutes(ticket.reported_datetime, resolution) - int(ticket.paused_sla_minutes or 0),
		)
	elif resolution_due and now > resolution_due:
		ticket.resolution_sla_status = "Breached"
	elif resolution_due:
		ticket.resolution_sla_status = _progress_status(ticket.reported_datetime, resolution_due, now)

	ticket.response_sla_percentage = _percentage(ticket.reported_datetime, response_due, now)
	ticket.resolution_sla_percentage = _percentage(ticket.reported_datetime, resolution_due, now)


def _progress_status(start, due, now):
	pct = _percentage(start, due, now)
	return "At Risk" if pct >= 75 else "Within SLA"


def _percentage(start, due, now):
	if not start or not due:
		return 0
	start = get_datetime(start)
	due = get_datetime(due)
	total = (due - start).total_seconds()
	if total <= 0:
		return 100
	return min(100, max(0, ((now - start).total_seconds() / total) * 100))


def _elapsed_minutes(start, end):
	if not start or not end:
		return 0
	start = get_datetime(start)
	end = get_datetime(end)
	return max(0, int((end - start).total_seconds() // 60))
