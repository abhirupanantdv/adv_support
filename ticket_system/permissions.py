import frappe

# Roles that already manage every service ticket. A user who also has Customer
# must not be limited to the portal filter.
UNRESTRICTED_ROLES = {
	"System Manager",
	"Service Manager",
	"Service Dispatcher",
	"Service Technician",
	"Service Billing User",
	"Service Auditor",
	"IT Service Analyst",
	"IT Service Executive",
}


def ensure_customer_ticket_read():
	"""Let a Customer website user open a ticket. The portal filter decides which ones."""
	if not frappe.db.exists("DocType", "Service Ticket") or not frappe.db.exists("Role", "Customer"):
		return
	if frappe.db.exists("Custom DocPerm", {"parent": "Service Ticket", "role": "Customer", "permlevel": 0}):
		return
	from frappe.permissions import add_permission

	add_permission("Service Ticket", "Customer", 0, "read")
	frappe.clear_cache(doctype="Service Ticket")


def service_ticket_has_permission(doc, ptype="read", user=None, debug=False):
	user = user or frappe.session.user
	if not _limit_to_portal(user):
		return True
	return _matches_portal_user(doc, user)


def service_ticket_query(user, doctype="Service Ticket"):
	if not _limit_to_portal(user):
		return ""
	from ticket_system.api import _account_ids, _portal_emails, customer_for_account

	customer = customer_for_account(user)
	emails = [email.lower() for email in _portal_emails(_account_ids(user))]
	table = f"`tab{doctype}`"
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


def _limit_to_portal(user):
	if not user or user in {"Guest", "Administrator"}:
		return False
	roles = set(frappe.get_roles(user))
	if roles.intersection(UNRESTRICTED_ROLES):
		return False
	return "Customer" in roles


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
