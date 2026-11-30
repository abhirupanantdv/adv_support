import re
from email.utils import parseaddr

import frappe

from ticket_system.api import _doctypes, _plain, _to_html, customer_for_account
from ticket_system.ticket_reply import _user_by_email

MANAGER_ROLES = ("Service Manager", "System Manager")
TICKET_ID = re.compile(r"\bST-\d{4}-\d+\b", re.IGNORECASE)
SUBJECT_PREFIX = re.compile(r"(^\s*(fw|fwd|wg)[^:]*:|\s*(re|aw)[^:]*:\s*)*", re.IGNORECASE)
EMAIL_ADDRESS = re.compile(r"[\w.+-]+@[\w.-]+\.\w+")
HTML_TAG = re.compile(r"<\w+[^>]*>")


def preserve_support_mail_ticket(doc, method=None):
	if doc.flags.get("from_support_mail"):
		doc.reply_to_ticket = ""


def create_ticket_from_support_mail(doc, method=None):
	try:
		_create_ticket_from_support_mail(doc)
	except Exception:
		frappe.log_error(title="Support mail ticket", message=frappe.get_traceback())


def _create_ticket_from_support_mail(doc):
	if doc.sent_or_received != "Received" or doc.communication_medium != "Email":
		return
	if doc.reference_doctype and doc.reference_name:
		return
	if not _addressed_to_manager(doc):
		return

	sender = _sender(doc)
	user = _enabled_user(sender)
	if not user:
		return
	customer = customer_for_account(user)
	if not customer:
		return

	ticket_doctype = _doctypes()["ticket"]
	existing = _existing_ticket(doc, ticket_doctype, customer)
	if existing:
		_add_reply(doc, ticket_doctype, existing, user)
		_link(doc, ticket_doctype, existing)
		return

	ticket = _open_ticket(doc, ticket_doctype, customer, sender)
	_link(doc, ticket_doctype, ticket.name)


def _addressed_to_manager(doc):
	managers = _manager_addresses()
	if not managers:
		return False
	return bool(managers & _recipient_addresses(doc))


def _manager_addresses():
	addresses = set()
	for role in MANAGER_ROLES:
		if not frappe.db.exists("Role", role):
			continue
		users = frappe.get_all(
			"Has Role",
			filters={"role": role, "parenttype": "User"},
			pluck="parent",
		)
		for user in users:
			user = str(user or "").strip()
			if not user or not frappe.db.get_value("User", user, "enabled"):
				continue
			if "@" in user:
				addresses.add(user.lower())
			email = frappe.db.get_value("User", user, "email")
			if email and "@" in str(email):
				addresses.add(str(email).strip().lower())
	return addresses


def _recipient_addresses(doc):
	raw = " ".join(str(doc.get(field) or "") for field in ("recipients", "cc"))
	found = {match.lower() for match in EMAIL_ADDRESS.findall(raw)}
	account = str(doc.get("email_account") or "").strip()
	if account and frappe.db.exists("Email Account", account):
		email_id = frappe.db.get_value("Email Account", account, "email_id")
		if email_id and "@" in str(email_id):
			found.add(str(email_id).strip().lower())
	return found


def _sender(doc):
	value = str(doc.get("sender") or "").strip()
	email = parseaddr(value)[1] or value
	return email.strip().lower()


def _enabled_user(email):
	user = _user_by_email(email)
	if not user or user == "Guest":
		return ""
	if not frappe.db.get_value("User", user, "enabled"):
		return ""
	return user


def _existing_ticket(doc, ticket_doctype, customer):
	names = []
	parent = str(doc.get("in_reply_to") or "").strip()
	if parent and frappe.db.exists("Communication", parent):
		reference = frappe.db.get_value(
			"Communication", parent, ["reference_doctype", "reference_name"], as_dict=True
		)
		if reference and reference.reference_doctype == ticket_doctype and reference.reference_name:
			names.append(reference.reference_name)
	for match in TICKET_ID.findall(str(doc.get("subject") or "")):
		names.append(match.upper())
	seen = []
	for name in names:
		if name in seen:
			continue
		seen.append(name)
		if not frappe.db.exists(ticket_doctype, name):
			continue
		if frappe.db.get_value(ticket_doctype, name, "customer") == customer:
			return name
	return ""


def _open_ticket(doc, ticket_doctype, customer, sender):
	meta = frappe.get_meta(ticket_doctype)
	subject = _subject(doc)
	payload = {
		"doctype": ticket_doctype,
		"customer": customer,
		"subject": subject,
		"contact_email": sender,
		"reported_by": sender,
		"source": "Email",
		"detection_source": "Email",
		"status": "Open",
	}
	series = "ST-.YYYY.-.#####"
	series_field = meta.get_field("naming_series")
	if series_field:
		payload["naming_series"] = series
	description = _body(doc)
	if description and meta.has_field("description"):
		payload["description"] = description
	ticket = frappe.get_doc(payload)
	ticket.flags.from_support_mail = True
	ticket.insert(ignore_permissions=True)
	return ticket


def _add_reply(doc, ticket_doctype, ticket_name, user):
	full_name = frappe.db.get_value("User", user, "full_name") or user
	content = _body(doc) or _to_html(_subject(doc))
	frappe.flags.skip_ticket_reply_email = True
	try:
		frappe.get_doc(
			{
				"doctype": "Comment",
				"comment_type": "Comment",
				"reference_doctype": ticket_doctype,
				"reference_name": ticket_name,
				"comment_email": user,
				"comment_by": full_name,
				"content": content,
			}
		).insert(ignore_permissions=True)
	finally:
		frappe.flags.skip_ticket_reply_email = False


def _link(doc, ticket_doctype, ticket_name):
	frappe.db.set_value(
		"Communication",
		doc.name,
		{"reference_doctype": ticket_doctype, "reference_name": ticket_name},
		update_modified=False,
	)
	doc.reference_doctype = ticket_doctype
	doc.reference_name = ticket_name


def _subject(doc):
	text = SUBJECT_PREFIX.sub("", str(doc.get("subject") or ""))
	text = " ".join(text.split())
	return (text or "Email")[:140]


def _body(doc):
	content = str(doc.get("content") or "").strip()
	text = str(doc.get("text_content") or "").strip()
	if content and HTML_TAG.search(content):
		return content
	plain = text or _plain(content) or content
	plain = plain.strip()
	if not plain:
		return ""
	return _to_html(plain)
