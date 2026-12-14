"""Created-mail queue, acknowledgement when that mail is Sent, and the resolution request."""

from __future__ import annotations

import frappe
from frappe.email.doctype.email_queue.email_queue import EmailQueue
from frappe.utils import get_datetime, get_url

from ticket_system.service_operations.services.desk_mail import (
	CREATED_MESSAGE,
	CREATED_SUBJECT,
	DETAILS_MESSAGE,
	DETAILS_SUBJECT,
	RESOLUTION_MESSAGE,
	RESOLUTION_SUBJECT,
	render_letter,
)
from ticket_system.service_operations.services.mail import queue_document_mail
from ticket_system.status_pass import make_resolution_pass


def queue_created_email(ticket) -> str | None:
	"""The Customer ticket notification is the received letter. Link its queue once it exists."""
	if isinstance(ticket, str):
		ticket = frappe.get_doc("Service Ticket", ticket)
	if ticket.reply_to_ticket or ticket.acknowledgement_queue:
		return ticket.acknowledgement_queue
	if "@" not in str(ticket.contact_email or ""):
		return None
	ticket_name = ticket.name

	def bind(name=ticket_name):
		_bind_customer_confirmation(name)

	frappe.db.after_commit.add(bind)
	return None


def _bind_customer_confirmation(ticket_name):
	"""Point acknowledgement at the Customer ticket notification's email queue."""
	row = frappe.db.get_value(
		"Service Ticket",
		ticket_name,
		["contact_email", "acknowledgement_queue", "acknowledgement_applied", "reply_to_ticket"],
		as_dict=True,
	)
	if not row or row.acknowledgement_queue or row.acknowledgement_applied or row.reply_to_ticket:
		return
	email = str(row.contact_email or "").strip().lower()
	if "@" not in email:
		return
	for queue in frappe.get_all(
		"Email Queue",
		filters={"reference_doctype": "Service Ticket", "reference_name": ticket_name},
		fields=["name", "status", "creation"],
		order_by="creation asc",
	):
		recipients = [str(item or "").strip().lower() for item in frappe.get_all(
			"Email Queue Recipient", filters={"parent": queue.name}, pluck="recipient"
		)]
		if email not in recipients:
			continue
		frappe.db.set_value(
			"Service Ticket",
			ticket_name,
			"acknowledgement_queue",
			queue.name,
			update_modified=False,
		)
		frappe.db.commit()
		if queue.status == "Sent":
			apply_acknowledgement(ticket_name, queue.creation)
		return


class ServiceEmailQueue(EmailQueue):
	"""Email Queue marks itself Sent with set_value, which skips on_update."""

	def update_status(self, status, commit=False, **kwargs):
		super().update_status(status, commit=commit, **kwargs)
		if status != "Sent":
			return
		try:
			self.status = "Sent"
			sent_at = frappe.db.get_value("Email Queue", self.name, "modified")
			if sent_at:
				self.modified = sent_at
			on_email_queue_update(self)
		except Exception:
			frappe.log_error(title="Service Ticket acknowledgement")


def apply_pending_acknowledgements():
	"""Stamp tickets whose confirmation mail is already Sent."""
	if not frappe.db.exists("DocType", "Service Ticket"):
		return
	if not frappe.get_meta("Service Ticket").has_field("acknowledgement_queue"):
		return
	pending = frappe.get_all(
		"Service Ticket",
		filters={"acknowledgement_applied": 0, "acknowledgement_queue": ["is", "set"]},
		fields=["name", "acknowledgement_queue"],
	)
	for row in pending:
		status, sent_at = frappe.db.get_value("Email Queue", row.acknowledgement_queue, ["status", "modified"]) or (None, None)
		if status != "Sent":
			continue
		try:
			apply_acknowledgement(row.name, sent_at)
		except Exception:
			frappe.log_error(title=f"Service Ticket acknowledgement {row.name}")


def on_email_queue_update(doc, method=None):
	if doc.status != "Sent" or frappe.flags.get("in_ticket_ack"):
		return
	if not frappe.db.exists("DocType", "Service Ticket"):
		return
	if not frappe.get_meta("Service Ticket").has_field("acknowledgement_queue"):
		return
	ticket_name = frappe.db.get_value(
		"Service Ticket",
		{"acknowledgement_queue": doc.name, "acknowledgement_applied": 0},
		"name",
	)
	if not ticket_name:
		return
	frappe.flags.in_ticket_ack = True
	try:
		apply_acknowledgement(ticket_name, doc.modified)
	finally:
		frappe.flags.in_ticket_ack = False


def apply_acknowledgement(ticket_name, sent_at):
	"""Stamp acknowledgement from the moment the created email was sent."""
	ticket = frappe.get_doc("Service Ticket", ticket_name)
	if ticket.acknowledgement_applied:
		return ticket
	sent_at = get_datetime(sent_at)
	if not ticket.acknowledged_at:
		ticket.acknowledged_at = sent_at
	announce = ticket.status in {"New", "Open", "Assigned"}
	if ticket.status == "New":
		ticket.status = "Open"
	ticket.acknowledgement_applied = 1
	previous_flag = frappe.flags.in_ticket_ack
	frappe.flags.in_ticket_ack = True
	try:
		ticket.save(ignore_permissions=True)
	finally:
		frappe.flags.in_ticket_ack = previous_flag
	if announce:
		send_opened_notice(ticket)
	return ticket


def send_opened_notice(ticket) -> None:
	"""The opened letter follows the received letter, once the ticket is opened."""
	recipient = str(ticket.contact_email or "").strip()
	if "@" not in recipient:
		return
	subject, message = render_letter(CREATED_SUBJECT, CREATED_MESSAGE, ticket)
	queue_document_mail("Service Ticket", ticket.name, [recipient], subject, message, raw_html=True)


def send_resolution_request(ticket) -> None:
	recipient = str(ticket.contact_email or "").strip()
	if "@" not in recipient or ticket.resolution_decision == "Approved":
		return
	token = make_resolution_pass(ticket.name)
	if not token:
		return
	subject, message = render_letter(
		RESOLUTION_SUBJECT,
		RESOLUTION_MESSAGE,
		ticket,
		review_url=get_url(f"/ticket/resolution/{token}"),
	)
	queue_document_mail("Service Ticket", ticket.name, [recipient], subject, message, raw_html=True)


def send_details_request(ticket) -> None:
	recipient = str(ticket.contact_email or "").strip()
	if "@" not in recipient:
		ticket.add_comment("Comment", "Customer details are missing and there is no contact email to write to.")
		return
	subject, message = render_letter(DETAILS_SUBJECT, DETAILS_MESSAGE, ticket)
	queue_document_mail("Service Ticket", ticket.name, [recipient], subject, message, raw_html=True)
