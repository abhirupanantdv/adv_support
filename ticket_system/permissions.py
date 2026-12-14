import frappe

from ticket_system.service_operations.services.permissions import get_employee_for_user

# Roles that manage or audit every service ticket. A user with one of these roles
# sees all tickets even if they also hold Customer or Technician roles.
UNRESTRICTED_ROLES = {
	"System Manager",
	"Service Manager",
	"Service Dispatcher",
	"Service Billing User",
	"Service Auditor",
	"IT Service Analyst",
	"IT Service Executive",
	"ITSM Service Manager",
	"ITSM Administrator",
	"ITSM Service Desk User",
}

TECHNICIAN_ROLES = {
	"Service Technician",
	"Service Engineer",
	"ITSM Technician",
}


def ensure_customer_ticket_read():
	"""Let a Customer website user open and create a ticket. The portal filter decides which ones."""
	if not frappe.db.exists("DocType", "Service Ticket") or not frappe.db.exists("Role", "Customer"):
		return
	from frappe.permissions import add_permission, update_permission_property

	filters = {"parent": "Service Ticket", "role": "Customer", "permlevel": 0, "if_owner": 0}
	if not frappe.db.exists("Custom DocPerm", filters):
		add_permission("Service Ticket", "Customer", 0, "read")

	current = frappe.db.get_value("Custom DocPerm", filters, ["read", "create"], as_dict=True)
	if not current:
		return
	changed = False
	if not current.read:
		update_permission_property("Service Ticket", "Customer", 0, "read", 1, validate=False)
		changed = True
	if not current.create:
		update_permission_property("Service Ticket", "Customer", 0, "create", 1, validate=False)
		changed = True
	if changed:
		from frappe.core.doctype.doctype.doctype import validate_permissions_for_doctype

		validate_permissions_for_doctype("Service Ticket")
		frappe.clear_cache(doctype="Service Ticket")
	ensure_desk_handover_access()


# Roles that already write a Service Ticket. They also read and write the staff-only handover.
DESK_HANDOVER_ROLES = (
	"Service Manager",
	"Service Dispatcher",
	"Service Technician",
	"System Manager",
	"ITSM Service Manager",
	"ITSM Administrator",
	"ITSM Service Desk User",
	"ITSM Technician",
)


def ensure_desk_handover_access():
	"""Keep staff handover access when Custom DocPerm replaces the DocType permissions."""
	if not frappe.db.exists("DocType", "Service Ticket"):
		return
	if not frappe.db.exists("Custom DocPerm", {"parent": "Service Ticket"}):
		return
	from frappe.permissions import add_permission, update_permission_property

	changed = False
	for role in DESK_HANDOVER_ROLES:
		if not frappe.db.exists("Role", role):
			continue
		filters = {"parent": "Service Ticket", "role": role, "permlevel": 1, "if_owner": 0}
		if not frappe.db.exists("Custom DocPerm", filters):
			add_permission("Service Ticket", role, 1, "read")
			changed = True
		current = frappe.db.get_value("Custom DocPerm", filters, ["read", "write"], as_dict=True)
		if not current:
			continue
		if not current.read:
			update_permission_property("Service Ticket", role, 1, "read", 1, validate=False)
			changed = True
		if not current.write:
			update_permission_property("Service Ticket", role, 1, "write", 1, validate=False)
			changed = True
	if changed:
		frappe.clear_cache(doctype="Service Ticket")


def service_ticket_has_permission(doc, ptype="read", user=None, debug=False):
	user = user or frappe.session.user
	if not user or user in {"Guest", "Administrator"}:
		return True
	roles = set(frappe.get_roles(user))
	if roles.intersection(UNRESTRICTED_ROLES):
		return True
	if roles.intersection(TECHNICIAN_ROLES):
		if ptype == "create" or doc.is_new():
			return True
		employee = get_employee_for_user(user)
		if not employee:
			return False
		return bool(
			frappe.db.exists(
				"Service Job",
				{"service_ticket": doc.name, "assigned_technician": employee},
			)
		)
	if "Customer" in roles:
		return _matches_portal_user(doc, user)
	return True


def service_ticket_query(user, doctype="Service Ticket"):
	user = user or frappe.session.user
	if not user or user in {"Guest", "Administrator"}:
		return ""
	roles = set(frappe.get_roles(user))
	if roles.intersection(UNRESTRICTED_ROLES):
		return ""
	table = f"`tab{doctype}`"
	if roles.intersection(TECHNICIAN_ROLES):
		employee = get_employee_for_user(user)
		if not employee:
			return "1=0"
		return (
			f"{table}.name in (select service_ticket from `tabService Job` "
			f"where assigned_technician = {frappe.db.escape(employee)} and service_ticket is not null)"
		)
	if "Customer" not in roles:
		return ""
	from ticket_system.api import _account_ids, _portal_emails, customer_for_account

	customer = customer_for_account(user)
	emails = [email.lower() for email in _portal_emails(_account_ids(user))]
	parts = []
	if customer:
		parts.append(f"{table}.customer = {frappe.db.escape(customer)}")
	if emails:
		listed = ", ".join(frappe.db.escape(email) for email in emails)
		parts.append(f"lower(ifnull({table}.contact_email, '')) in ({listed})")
		parts.append(f"lower(ifnull({table}.reported_by, '')) in ({listed})")
	if not parts:
		return f"{table}.name is null"
	return "(" + " or ".join(parts) + ")"


def _matches_portal_user(doc, user):
	from ticket_system.api import _account_ids, _portal_emails, customer_for_account

	emails = {email.lower() for email in _portal_emails(_account_ids(user))}
	contact = str(doc.get("contact_email") or "").strip().lower()
	reported = str(doc.get("reported_by") or "").strip().lower()
	if contact and contact in emails:
		return True
	if reported and reported in emails:
		return True
	customer = str(doc.get("customer") or "").strip()
	if not customer:
		return False
	return customer == customer_for_account(user)
