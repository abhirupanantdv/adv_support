"""Queue email for a Service Ticket and record which Email Queue row was created."""

from __future__ import annotations

import frappe


def customer_update_recipients(ticket) -> list[str]:
	"""The contact and the person who created the ticket. One copy when they share an address."""
	found = []
	seen = set()
	for fieldname in ("contact_email", "reported_by"):
		email = str(ticket.get(fieldname) or "").strip()
		key = email.lower()
		if "@" not in key or key in seen:
			continue
		seen.add(key)
		found.append(email)
	return found


def default_outgoing_sender() -> str | None:
	"""Mailbox Hostinger will accept. Any other From address is rejected."""
	if not frappe.db.exists("DocType", "Email Account"):
		return None
	account = frappe.db.get_value(
		"Email Account",
		{"enable_outgoing": 1, "default_outgoing": 1},
		["name", "email_id"],
		as_dict=True,
	)
	email_id = str(account.email_id or "").strip() if account else ""
	if "@" not in email_id:
		return None
	return f"{account.name} <{email_id}>"


def queue_document_mail(doctype, name, recipients, subject, message, raw_html=False) -> str | None:
	recipients = [email for email in dict.fromkeys(str(email or "").strip() for email in recipients) if "@" in email]
	if not recipients or not frappe.db.exists("DocType", "Email Queue"):
		return None
	try:
		queue = frappe.sendmail(
			recipients=recipients,
			sender=default_outgoing_sender(),
			subject=subject,
			message=message,
			reference_doctype=doctype,
			reference_name=name,
			delayed=True,
			now=False,
			raw_html=raw_html,
			add_css=not raw_html,
			add_unsubscribe_link=0,
		)
	except Exception:
		frappe.log_error(title="Service ticket email", message=frappe.get_traceback())
		return None
	if not queue or isinstance(queue, list):
		return None
	return queue.name


def notify_users(users, ticket_name, title, text) -> None:
	actor = frappe.session.user if frappe.session.user and frappe.db.exists("User", frappe.session.user) else None
	for user in dict.fromkeys(str(user or "").strip() for user in users):
		if not user or user in {"Guest", "Administrator"}:
			continue
		if not frappe.db.get_value("User", user, "enabled"):
			continue
		try:
			frappe.get_doc(
				{
					"doctype": "Notification Log",
					"type": "Alert",
					"document_type": "Service Ticket",
					"document_name": ticket_name,
					"title": title,
					"subject": title,
					"description": text,
					"for_user": user,
					"from_user": actor,
				}
			).insert(ignore_permissions=True)
		except Exception:
			frappe.log_error(title="Service ticket notification", message=frappe.get_traceback())
