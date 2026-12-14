"""Assignment groups, manager checks, and the L1 queue used by new and reopened tickets."""

from __future__ import annotations

import frappe
from frappe.utils import escape_html, now_datetime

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


def group_manager(group_name) -> str | None:
	if not group_name or not frappe.db.exists("ITSM Assignment Group", group_name):
		return None
	return frappe.db.get_value("ITSM Assignment Group", group_name, "manager")


def place_on_group_manager(ticket) -> None:
	"""The group's manager holds the ticket. A later status is left where it is."""
	manager = group_manager(ticket.assignment_group)
	if not manager:
		frappe.throw("Set a manager on the assignment group before placing the ticket.")
	ticket.assigned_to = manager
	ticket.accepted_by = None
	ticket.flags.group_manager_hold = True
	if ticket.status in {"New", "Open"}:
		ticket.status = "Assigned"
		if not ticket.first_response_datetime:
			ticket.first_response_datetime = now_datetime()


def assign_initial_group(ticket) -> None:
	"""New tickets land on the request-type group, otherwise the site L1 group, held by that manager."""
	if not ticket.is_new() or ticket.reply_to_ticket:
		return
	if not ticket.assignment_group:
		ticket.assignment_group = default_l1_group()
	if ticket.assignment_group:
		place_on_group_manager(ticket)


def assign_l1_queue(ticket) -> None:
	group_name = default_l1_group()
	if not group_name:
		frappe.throw("Set the default L1 assignment group in IT Service Settings before returning a ticket to L1.")
	ticket.assignment_group = group_name
	place_on_group_manager(ticket)


def locked_assignment(ticket) -> tuple[str | None, str | None]:
	"""Read the holder under a row lock so a second accept cannot overwrite the first."""
	if not ticket.name or ticket.is_new():
		return None, None
	row = frappe.db.sql(
		"""select assigned_to, accepted_by from `tabService Ticket` where name = %s for update""",
		ticket.name,
		as_dict=True,
	)
	if not row:
		return None, None
	return row[0].assigned_to or None, row[0].accepted_by or None


def guard_assignment(ticket) -> None:
	"""A member may accept a manager-held ticket. Once accepted, nobody else can take it."""
	if ticket.flags.get("group_manager_hold"):
		ticket.accepted_by = None
		ticket.flags.group_manager_hold = False
		return
	if ticket.is_new():
		return
	db_assigned, db_accepted = locked_assignment(ticket)
	new_user = ticket.assigned_to or None
	if ticket.flags.get("accepting_ticket"):
		ticket.accepted_by = frappe.session.user
	else:
		ticket.accepted_by = db_accepted
	if db_accepted and (db_assigned or None) != new_user:
		frappe.throw(
			"This ticket has been accepted and cannot be taken by someone else.",
			frappe.PermissionError,
		)
	old_user = db_assigned or None
	if old_user == new_user:
		return
	if ticket.status in {"Closed", "Cancelled"}:
		frappe.throw("A closed ticket stays with the person who has it.")
	if not ticket.assignment_group:
		frappe.throw("Set an assignment group before assigning a person.")
	if not new_user:
		frappe.throw("Return the ticket to the desk manager instead of leaving it unassigned.")
	manager = group_manager(ticket.assignment_group)
	if new_user not in set(group_users(ticket.assignment_group)):
		frappe.throw("Assign the ticket to the desk manager or an active member of this help desk.")
	accepting = new_user == frappe.session.user and (not old_user or old_user == manager)
	if not accepting and frappe.session.user != manager:
		frappe.throw("Only the desk manager can assign this ticket to a member.", frappe.PermissionError)
	if ticket.status in {"New", "Open"}:
		ticket.status = "Assigned"
		if not ticket.first_response_datetime:
			ticket.first_response_datetime = now_datetime()


def groups_for_user(user=None) -> list[str]:
	user = user or frappe.session.user
	names = set(frappe.get_all("ITSM Assignment Group", filters={"manager": user}, pluck="name"))
	names.update(
		frappe.get_all(
			"Assignment Group Member",
			filters={"user": user, "active": 1, "parenttype": "ITSM Assignment Group"},
			pluck="parent",
		)
	)
	return list(names)


def manager_held_groups(user=None) -> list[dict]:
	"""Groups whose manager still holds the ticket, limited to the user's desks unless they manage all."""
	user = user or frappe.session.user
	filters = {"manager": ["is", "set"]}
	if not set(frappe.get_roles(user)).intersection(MANAGER_ROLES):
		names = groups_for_user(user)
		if not names:
			return []
		filters["name"] = ["in", names]
	return frappe.get_all("ITSM Assignment Group", filters=filters, fields=["name", "manager"])


@frappe.whitelist()
def queue_button_state(ticket):
	"""Whether the signed-in user may accept or assign this ticket, without reading the desk."""
	doc = frappe.get_doc("Service Ticket", ticket)
	doc.check_permission("read")
	if doc.status in {"Closed", "Cancelled"} or not doc.assignment_group:
		return {"can_accept": False, "can_assign": False}
	manager = group_manager(doc.assignment_group)
	users = set(group_users(doc.assignment_group))
	me = frappe.session.user
	held_by_manager = not doc.assigned_to or doc.assigned_to == manager
	return {
		"can_accept": bool(held_by_manager and me != manager and me in users),
		"can_assign": bool(manager and me == manager),
	}


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def group_user_query(doctype, txt, searchfield, start, page_len, filters):
	users = group_users((filters or {}).get("assignment_group"))
	if not users:
		return []
	return frappe.get_all(
		"User",
		filters={"name": ["in", users], "enabled": 1, searchfield: ["like", f"%{txt}%"]},
		fields=["name", "full_name"],
		start=start,
		page_length=page_len,
		as_list=True,
	)


def email_acceptance(ticket) -> None:
	"""Tell the help desk that a member has accepted the ticket."""
	if not ticket.assignment_group or not ticket.assigned_to:
		return
	owner = frappe.db.get_value("User", ticket.assigned_to, "full_name") or ticket.assigned_to
	reason = f"Accepted by {owner}"
	subject = f"AnantDV Help Desk: {ticket.name} — {reason}"
	_, body = render_letter(
		subject,
		helpdesk_notice(
			escape_html(reason),
			f"{escape_html(owner)} has accepted this ticket and will carry the work.",
			"The ticket has been accepted and is no longer waiting in the group queue. "
			"Record all progress on the ticket. Do not write to the customer from a personal mailbox.",
		),
		ticket,
	)
	queue_document_mail(
		"Service Ticket", ticket.name, group_recipients(ticket.assignment_group), subject, body, raw_html=True
	)
	notify_users(group_users(ticket.assignment_group), ticket.name, subject, reason)


def _mail_text(value) -> str:
	return escape_html(value or "").replace("{", "&#123;").replace("}", "&#125;")


def email_group(ticket, reason, work_done=None, findings=None) -> None:
	if not ticket.assignment_group:
		return
	lead = (
		"This ticket has been placed with your assignment group. "
		"Please review the official record below and accept it if you are the member who will carry the work."
	)
	if work_done or findings:
		lead = (
			"This ticket has been placed with your assignment group.<br><br>"
			f"<strong>Work done</strong><br>{_mail_text(work_done)}<br><br>"
			f"<strong>Findings</strong><br>{_mail_text(findings)}"
		)
	subject = f"AnantDV Help Desk: {ticket.name} — {reason}"
	_, body = render_letter(
		subject,
		helpdesk_notice(escape_html(reason), lead),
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
