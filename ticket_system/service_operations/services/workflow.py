"""Assignment groups, manager checks, and the L1 queue used by new and reopened tickets."""

from __future__ import annotations

import frappe
from frappe.utils import escape_html

from ticket_system.service_operations.services.desk_mail import helpdesk_notice, render_letter
from ticket_system.service_operations.services.mail import notify_users, queue_document_mail


MANAGER_ROLES = {"Service Manager", "ITSM Service Manager", "System Manager"}


def group_recipients(group_name) -> list[str]:
	if not group_name or not frappe.db.exists("ITSM Assignment Group", group_name):
		return []
	group = frappe.get_doc("ITSM Assignment Group", group_name)
	emails = []
	if group.manager:
		email = frappe.db.get_value("User", group.manager, "email")
		if email:
			emails.append(email)
	for member in group.get("members") or []:
		if not member.get("active") or not member.get("user"):
			continue
		email = frappe.db.get_value("User", member.user, "email")
		if email:
			emails.append(email)
	return list(dict.fromkeys(emails))


def group_users(group_name) -> list[str]:
	if not group_name or not frappe.db.exists("ITSM Assignment Group", group_name):
		return []
	group = frappe.get_doc("ITSM Assignment Group", group_name)
	users = []
	if group.manager:
		users.append(group.manager)
	for member in group.get("members") or []:
		if member.get("active") and member.get("user"):
			users.append(member.user)
	return list(dict.fromkeys(users))


def manager_users(ticket) -> list[str]:
	if ticket.assignment_group:
		manager = frappe.db.get_value("ITSM Assignment Group", ticket.assignment_group, "manager")
		if manager:
			return [manager]
	found = []
	for role in ("Service Manager", "ITSM Service Manager"):
		if not frappe.db.exists("Role", role):
			continue
		found.extend(
			frappe.get_all("Has Role", filters={"role": role, "parenttype": "User"}, pluck="parent")
		)
	return list(dict.fromkeys(found))


def can_manage_ticket(ticket) -> bool:
	if set(frappe.get_roles()).intersection(MANAGER_ROLES):
		return True
	if not ticket.assignment_group:
		return False
	manager = frappe.db.get_value("ITSM Assignment Group", ticket.assignment_group, "manager")
	return bool(manager and manager == frappe.session.user)


def require_manager(ticket) -> None:
	if not can_manage_ticket(ticket):
		frappe.throw(
			"Only the assignment group manager, a Service Manager, or an ITSM Service Manager can decide this.",
			frappe.PermissionError,
		)


def default_l1_group() -> str | None:
	if not frappe.db.exists("DocType", "IT Service Settings"):
		return None
	group_name = frappe.db.get_single_value("IT Service Settings", "default_l1_assignment_group")
	if group_name and frappe.db.exists("ITSM Assignment Group", group_name):
		return group_name
	return None


def assign_initial_group(ticket) -> None:
	"""New tickets with no group land on the request-type group, otherwise the site L1 group."""
	if not ticket.is_new() or ticket.assignment_group or ticket.reply_to_ticket:
		return
	ticket.assignment_group = default_l1_group()


def assign_l1_queue(ticket) -> None:
	group_name = default_l1_group()
	if not group_name:
		frappe.throw("Set the default L1 assignment group in IT Service Settings before returning a ticket to L1.")
	ticket.assignment_group = group_name
	ticket.assigned_to = None


def email_group(ticket, reason) -> None:
	if not ticket.assignment_group:
		return
	subject = f"AnantDV Help Desk: {ticket.name} — {reason}"
	_, body = render_letter(
		subject,
		helpdesk_notice(
			escape_html(reason),
			"This ticket has been placed with your assignment group. "
			"Please review the official record below and accept it if you are the member who will carry the work.",
		),
		ticket,
	)
	queue_document_mail(
		"Service Ticket", ticket.name, group_recipients(ticket.assignment_group), subject, body, raw_html=True
	)
	notify_users(group_users(ticket.assignment_group), ticket.name, subject, reason)


def notify_managers(ticket, title, text) -> None:
	notify_users(manager_users(ticket), ticket.name, title, text)
	emails = []
	for user in manager_users(ticket):
		email = frappe.db.get_value("User", user, "email")
		if email:
			emails.append(email)
	_, body = render_letter(
		title,
		helpdesk_notice(escape_html(title), escape_html(text)),
		ticket,
	)
	queue_document_mail("Service Ticket", ticket.name, emails, title, body, raw_html=True)
