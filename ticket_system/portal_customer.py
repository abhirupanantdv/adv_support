import frappe

SKIP_USERS = {"Guest", "Administrator"}


def ensure_customer_for_user(doc, method=None):
	"""Create a Customer and Portal User row when a user has the Customer role."""
	if frappe.flags.in_install or frappe.flags.in_migrate or frappe.flags.in_patch:
		return
	if frappe.flags.creating_portal_customer:
		return
	_ensure_customer_for_user(doc)


def ensure_customers_for_customer_role():
	"""Map every user who already has the Customer role and no portal customer."""
	if not frappe.db.exists("DocType", "User") or not frappe.db.exists("DocType", "Has Role"):
		return
	if not _customer_doctypes_ready():
		return

	users = frappe.db.sql(
		"""
		select distinct parent
		from `tabHas Role`
		where role = 'Customer' and parenttype = 'User'
		"""
	)
	for (name,) in users:
		if not name or name in SKIP_USERS or not frappe.db.exists("User", name):
			continue
		try:
			frappe.db.savepoint("ticket_portal_customer")
			_ensure_customer_for_user(frappe.get_doc("User", name))
		except Exception:
			frappe.db.rollback(save_point="ticket_portal_customer")
			frappe.log_error(title="Customer portal user", message=frappe.get_traceback())
		else:
			frappe.db.release_savepoint("ticket_portal_customer")
	frappe.db.commit()


def _ensure_customer_for_user(doc):
	if not _should_map(doc):
		return
	if _portal_customer_for_user(doc):
		return

	email = _email(doc)
	matches = _customers_by_email(email) if email else []
	frappe.flags.creating_portal_customer = True
	try:
		if len(matches) == 1:
			_map_portal_user(matches[0], doc.name)
			_ensure_party_contact(matches[0], doc)
			return
		customer_name = _create_customer(doc)
		_ensure_party_contact(customer_name, doc)
	finally:
		frappe.flags.creating_portal_customer = False


def _should_map(doc):
	if not doc or not doc.get("name") or doc.name in SKIP_USERS:
		return False
	if not _customer_doctypes_ready():
		return False
	if any(row.role == "Customer" for row in (doc.get("roles") or [])):
		return True
	# The User form keeps roles in a child table that is already saved
	# before on_update. Read that table too, in case this document object
	# no longer has the rows in memory.
	return bool(
		frappe.db.exists(
			"Has Role",
			{"parent": doc.name, "parenttype": "User", "role": "Customer"},
		)
	)


def _customer_doctypes_ready():
	return frappe.db.exists("DocType", "Customer") and frappe.db.exists("DocType", "Portal User")


def _portal_customer_for_user(doc):
	ids = []
	for value in (doc.get("name"), doc.get("email"), doc.get("username")):
		text = str(value or "").strip()
		if text and text.lower() not in {item.lower() for item in ids}:
			ids.append(text)
	if not ids:
		return ""

	rows = frappe.db.sql(
		"""
		select parent
		from `tabPortal User`
		where parenttype = 'Customer' and lower(`user`) in %s
		limit 1
		""",
		(tuple(item.lower() for item in ids),),
	)
	if rows and frappe.db.exists("Customer", rows[0][0]):
		return rows[0][0]
	return ""


def _customers_by_email(email):
	email = email.strip().lower()
	found = []

	def add(name):
		name = str(name or "").strip()
		if not name or name in found:
			return
		if frappe.db.exists("Customer", name):
			found.append(name)

	if frappe.get_meta("Customer").has_field("email_id"):
		for (name,) in frappe.db.sql(
			"""
			select name from `tabCustomer`
			where lower(ifnull(email_id, '')) = %s
			limit 3
			""",
			email,
		):
			add(name)

	contacts = _contacts_for_email(email)
	if contacts and len(found) < 2 and frappe.db.exists("DocType", "Dynamic Link"):
		for (name,) in frappe.db.sql(
			"""
			select link_name from `tabDynamic Link`
			where parenttype = 'Contact'
				and link_doctype = 'Customer'
				and parent in %s
			limit 5
			""",
			(tuple(contacts),),
		):
			add(name)
	return found


def _contacts_for_email(email, limit=5):
	email = str(email or "").strip().lower()
	if not email or not frappe.db.exists("DocType", "Contact"):
		return []

	names = []

	def add(name):
		name = str(name or "").strip()
		if name and name not in names:
			names.append(name)

	if frappe.get_meta("Contact").has_field("email_id"):
		for (name,) in frappe.db.sql(
			"""
			select name from `tabContact`
			where lower(ifnull(email_id, '')) = %s
			limit %s
			""",
			(email, limit),
		):
			add(name)

	if len(names) < limit and frappe.db.exists("DocType", "Contact Email"):
		for (name,) in frappe.db.sql(
			"""
			select parent from `tabContact Email`
			where parenttype = 'Contact' and lower(email_id) = %s
			limit %s
			""",
			(email, limit),
		):
			add(name)
	return names[:limit]


def _map_portal_user(customer_name, user):
	customer = frappe.get_doc("Customer", customer_name)
	if any(str(row.user or "").lower() == user.lower() for row in customer.portal_users):
		return
	customer.append("portal_users", {"user": user})
	customer.flags.ignore_mandatory = True
	customer.save(ignore_permissions=True)


def _create_customer(doc):
	customer = frappe.new_doc("Customer")
	customer.customer_name = _display_name(doc)
	customer.customer_type = "Individual"
	group = _customer_group()
	territory = _territory()
	if group:
		customer.customer_group = group
	if territory:
		customer.territory = territory
	customer.append("portal_users", {"user": doc.name})
	customer.flags.ignore_mandatory = True
	customer.insert(ignore_permissions=True)
	return customer.name


def ensure_ticket_contact(customer, full_name, email, mobile="", user=""):
	"""Link a Contact for this customer. Creates one when the email is new. Never creates a User."""
	email = str(email or "").strip()
	customer = str(customer or "").strip()
	if not email or not customer or not frappe.db.exists("DocType", "Contact"):
		return ""
	if not frappe.db.exists("Customer", customer):
		return ""

	mobile = str(mobile or "").strip()[:140]
	user = str(user or "").strip()
	if user and not frappe.db.exists("User", user):
		user = ""

	existing = _contacts_for_email(email, limit=5)
	if existing:
		contact = frappe.get_doc("Contact", existing[0])
		changed = False
		if not contact.has_link("Customer", customer):
			contact.append("links", {"link_doctype": "Customer", "link_name": customer})
			changed = True
		if mobile and not (contact.mobile_no or "").strip():
			contact.add_phone(mobile, is_primary_mobile_no=1)
			changed = True
		if user and contact.meta.has_field("user") and not contact.user:
			contact.user = user
			changed = True
		if changed:
			contact.flags.ignore_mandatory = True
			contact.save(ignore_permissions=True)
		return contact.name

	display = str(full_name or "").strip() or email
	contact = frappe.new_doc("Contact")
	contact.first_name = display[:140]
	contact.append("email_ids", {"email_id": email, "is_primary": 1})
	contact.append("links", {"link_doctype": "Customer", "link_name": customer})
	if mobile:
		contact.append("phone_nos", {"phone": mobile, "is_primary_mobile_no": 1})
	if user and contact.meta.has_field("user"):
		contact.user = user
	contact.flags.ignore_mandatory = True
	contact.insert(ignore_permissions=True)
	return contact.name


def ensure_manager_account(full_name, email):
	"""Use the user for this email, or create a website user with a separate customer.

	The automatic customer hook is skipped during insert so the new contact link
	does not make this person a portal user of the ticket's customer.
	"""
	email = str(email or "").strip()
	if "@" not in email or not frappe.db.exists("DocType", "User"):
		return ""
	existing = _user_for_email(email)
	if existing:
		return existing

	from ticket_system.permissions import ensure_customer_ticket_read

	ensure_customer_ticket_read()
	display = str(full_name or "").strip() or email
	muted = bool(frappe.flags.mute_messages)
	frappe.flags.mute_messages = True
	frappe.flags.creating_portal_customer = True
	created = None
	try:
		user = frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": display[:140],
				"user_type": "Website User",
				"send_welcome_email": 1,
				"enabled": 1,
			}
		)
		user.flags.ignore_permissions = True
		user.insert(ignore_permissions=True)
		created = user
		if frappe.db.exists("Role", "Customer"):
			user.add_roles("Customer")
	except Exception:
		frappe.log_error(title="Ticket manager user", message=frappe.get_traceback())
		found = _user_for_email(email)
		created = frappe.get_doc("User", found) if found else None
	finally:
		frappe.flags.creating_portal_customer = False
		frappe.flags.mute_messages = muted

	if not created:
		return ""
	try:
		if not _portal_customer_for_user(created):
			_create_customer(created)
	except Exception:
		frappe.log_error(title="Ticket manager customer", message=frappe.get_traceback())
	return created.name


def _user_for_email(email):
	email = str(email or "").strip()
	if not email:
		return ""
	if frappe.db.exists("User", email):
		return email
	return frappe.db.get_value("User", {"email": email}, "name") or ""


def _ensure_party_contact(customer_name, doc):
	email = _email(doc)
	if not email or not frappe.db.exists("DocType", "Contact"):
		return

	existing = _contacts_for_email(email, limit=1)
	if existing:
		contact = frappe.get_doc("Contact", existing[0])
		if contact.has_link("Customer", customer_name):
			return
		contact.append("links", {"link_doctype": "Customer", "link_name": customer_name})
		contact.flags.ignore_mandatory = True
		contact.save(ignore_permissions=True)
		return

	contact = frappe.new_doc("Contact")
	contact.first_name = _display_name(doc)
	contact.append("email_ids", {"email_id": email, "is_primary": 1})
	contact.append("links", {"link_doctype": "Customer", "link_name": customer_name})
	if contact.meta.has_field("user"):
		contact.user = doc.name
	contact.flags.ignore_mandatory = True
	contact.insert(ignore_permissions=True)


def _customer_group():
	candidate = ""
	if frappe.db.exists("DocType", "Selling Settings"):
		candidate = frappe.db.get_single_value("Selling Settings", "customer_group") or ""
	if _is_leaf_customer_group(candidate):
		return candidate
	if _is_leaf_customer_group("Individual"):
		return "Individual"
	return frappe.db.get_value("Customer Group", {"is_group": 0}, "name") or ""


def _is_leaf_customer_group(name):
	if not name or not frappe.db.exists("Customer Group", name):
		return False
	return not frappe.db.get_value("Customer Group", name, "is_group")


def _territory():
	territory = ""
	if frappe.db.exists("DocType", "Selling Settings"):
		territory = frappe.db.get_single_value("Selling Settings", "territory") or ""
	if territory and frappe.db.exists("Territory", territory):
		return territory
	if frappe.db.exists("Territory", "All Territories"):
		return "All Territories"
	return frappe.db.get_value("Territory", {}, "name") or ""


def _email(doc):
	for value in (doc.get("email"), doc.get("name")):
		text = str(value or "").strip()
		if "@" in text:
			return text
	return ""


def _display_name(doc):
	full_name = str(doc.get("full_name") or "").strip()
	if full_name:
		return full_name
	parts = [doc.get("first_name"), doc.get("middle_name"), doc.get("last_name")]
	full_name = " ".join(str(part).strip() for part in parts if part and str(part).strip())
	if full_name:
		return full_name
	return _email(doc) or doc.name
