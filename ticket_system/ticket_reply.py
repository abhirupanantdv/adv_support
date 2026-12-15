import frappe


def email_customer_reply(doc, method=None):
	if doc.comment_type != "Comment" or not str(doc.comment_by or "").strip():
		return
	if not doc.reference_doctype or not doc.reference_name:
		return
	try:
		ticket = _ticket_row(doc.reference_doctype, doc.reference_name)
		if not ticket:
			return
		if _from_account(doc, ticket):
			_notify_desk(doc, ticket)
		else:
			_notify_customer(doc, ticket)
	except Exception:
		frappe.log_error(title="Service ticket reply email", message=frappe.get_traceback())


def _from_account(doc, ticket):
	from ticket_system.api import account_users

	users = set(account_users(ticket.get("customer")))
	if not users:
		return False
	owner = str(doc.owner or "").strip()
	emailed = str(doc.comment_email or "").strip()
	if owner in users or emailed in users:
		return True
	mapped = _user_by_email(emailed)
	return bool(mapped and mapped in users)


HUMAN_REPLY_COMMANDS = {"frappe.desk.form.utils.add_comment", "ticket_system.api.reply_ticket"}


def _is_human_reply(doc):
	"""True for a reply typed into the desk comment box or the portal chat.

	System notes such as "Ticket Created" are also Comments, but code writes them, so they
	must never be emailed to a customer.
	"""
	return str(frappe.form_dict.get("cmd") or "") in HUMAN_REPLY_COMMANDS


def _email_unregistered(doc, ticket, recipients):
	"""An unregistered sender has no portal, so every staff reply goes to the customer addresses."""
	if frappe.flags.get("skip_ticket_reply_email") or not _is_human_reply(doc):
		return
	author = str(doc.comment_email or "").strip().lower()
	recipients = [email for email in recipients if email.lower() != author]
	if not recipients:
		return
	frappe.sendmail(
		recipients=recipients,
		subject=f"Re: {_title(ticket)} ({ticket.name})",
		message=doc.content or "",
		reference_doctype=doc.reference_doctype,
		reference_name=ticket.name,
		delayed=True,
	)


def _notify_customer(doc, ticket):
	from ticket_system.service_operations.services.mail import customer_update_recipients

	recipients = customer_update_recipients(ticket)
	if ticket.get("ticket_user_type") == "Unregistered User":
		_email_unregistered(doc, ticket, recipients)
		return
	from ticket_system.api import account_users

	targets = account_users(ticket.get("customer"))
	if not targets:
		user = _user_by_email(recipients[0] if recipients else "")
		targets = [user] if user else []
	title = f"Service management replied on {ticket.name}"
	text = _snippet(doc.content)
	if _first_notice(doc.reference_doctype, ticket.name, targets) and recipients:
		subject = _title(ticket)
		frappe.sendmail(
			recipients=recipients,
			subject=f"Re: {subject} ({ticket.name})",
			message=doc.content or "",
			reference_doctype=doc.reference_doctype,
			reference_name=ticket.name,
			delayed=True,
		)
	for user in targets:
		_notify(user, doc, ticket.name, title, text)


def _notify_desk(doc, ticket):
	author = str(doc.owner or "").strip()
	users = _desk_users(ticket, author)
	if not users:
		return
	who = str(doc.comment_by or "Customer").strip() or "Customer"
	title = f"{who} replied on {ticket.name}"
	text = _snippet(doc.content)
	if _first_notice(doc.reference_doctype, ticket.name, users):
		subject = _title(ticket)
		frappe.sendmail(
			recipients=users,
			subject=f"Customer reply: {subject} ({ticket.name})",
			message=f"<p><b>{frappe.utils.escape_html(who)}</b> replied on {frappe.utils.escape_html(ticket.name)}.</p>{doc.content or ''}",
			reference_doctype=doc.reference_doctype,
			reference_name=ticket.name,
			delayed=True,
		)
	for user in users:
		_notify(user, doc, ticket.name, title, text)


def _first_notice(ticket_doctype, ticket_name, users):
	"""Email goes out once per ticket. Later chats only update the notification icon."""
	if frappe.flags.get("skip_ticket_reply_email"):
		return False
	users = [user for user in users if user]
	if not users:
		return False
	return not frappe.db.exists(
		"Notification Log",
		{
			"for_user": ["in", users],
			"document_type": ticket_doctype,
			"document_name": ticket_name,
		},
	)


def _notify(user, doc, ticket_name, title, text):
	user = str(user or "").strip()
	actor = str(doc.owner or "").strip()
	if not user or user in {"Guest", "Administrator"} or user == actor:
		return
	if not frappe.db.exists("User", user):
		return
	title = title[:140]
	open_rows = frappe.get_all(
		"Notification Log",
		filters={
			"for_user": user,
			"document_type": doc.reference_doctype,
			"document_name": ticket_name,
			"read": 0,
		},
		pluck="name",
		order_by="modified desc",
		limit_page_length=20,
	)
	if open_rows:
		frappe.db.set_value(
			"Notification Log",
			open_rows[0],
			{"title": title, "subject": title, "description": text, "email_content": text},
			update_modified=True,
		)
		if len(open_rows) > 1:
			frappe.db.set_value(
				"Notification Log",
				{"name": ["in", open_rows[1:]]},
				"read",
				1,
				update_modified=False,
			)
		frappe.publish_realtime("notification", after_commit=True, user=user)
		return
	notice = frappe.get_doc(
		{
			"doctype": "Notification Log",
			"type": "Alert",
			"document_type": doc.reference_doctype,
			"document_name": ticket_name,
			"title": title,
			"subject": title,
			"description": text,
			"for_user": user,
			"from_user": actor if actor and frappe.db.exists("User", actor) else None,
		}
	)
	notice.insert(ignore_permissions=True)


def _desk_users(ticket, author=""):
	found = []
	customer = _user_by_email(ticket.get("contact_email"))

	def add(user):
		user = str(user or "").strip()
		if not user or user in {"Guest", "Administrator", customer, author} or user in found:
			return
		if frappe.db.get_value("User", user, "enabled"):
			found.append(user)

	add(ticket.get("assigned_to"))
	technician = ticket.get("assigned_technician")
	if technician and frappe.db.exists("Employee", technician):
		add(frappe.db.get_value("Employee", technician, "user_id"))
	for row in frappe.get_all(
		"Comment",
		filters={"reference_doctype": _ticket_doctype(), "reference_name": ticket.name, "comment_type": "Comment"},
		fields=["owner", "comment_by", "comment_email"],
		limit_page_length=50,
	):
		if not str(row.comment_by or "").strip():
			continue
		contact = str(ticket.get("contact_email") or "").strip().lower()
		if contact and str(row.comment_email or "").strip().lower() == contact:
			continue
		add(row.owner)
	if found:
		return found
	if frappe.db.exists("Role", "Service Manager"):
		for user in frappe.get_all("Has Role", filters={"role": "Service Manager", "parenttype": "User"}, pluck="parent"):
			add(user)
	return found


def _ticket_row(ticket_doctype, name):
	if ticket_doctype != _ticket_doctype() or not frappe.db.exists(ticket_doctype, name):
		return None
	meta = frappe.get_meta(ticket_doctype)
	fields = ["name", "owner"]
	for field in ("subject", "customer", "contact_email", "assigned_to", "assigned_technician", "ticket_user_type"):
		if meta.has_field(field):
			fields.append(field)
	return frappe.db.get_value(ticket_doctype, name, fields, as_dict=True)


def _user_by_email(email):
	email = str(email or "").strip()
	if "@" not in email:
		return ""
	if frappe.db.exists("User", email):
		return email
	return frappe.db.get_value("User", {"email": email}, "name") or ""


def _title(ticket):
	return str(ticket.get("subject") or ticket.name).strip() or ticket.name


def _snippet(html):
	from ticket_system.api import _plain

	return _plain(html)[:500]


def _ticket_doctype():
	try:
		from ticket_system.api import _doctypes

		return _doctypes().get("ticket") or ""
	except Exception:
		return ""
