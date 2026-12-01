import frappe
from frappe import _


def validate(doc, method=None):
	from ticket_system.priority import normalize_doc_priority

	normalize_doc_priority(doc)
	if doc.flags.get("from_customer_portal") and doc.meta.has_field("source"):
		options = [line.strip() for line in str(doc.meta.get_field("source").options or "").split("\n") if line.strip()]
		if "Customer Portal" in options:
			doc.source = "Customer Portal"
	if not doc.meta.has_field("sub_category"):
		return
	sub_category = str(doc.get("sub_category") or "").strip()
	if not sub_category:
		return
	category = str(doc.get("category") or "").strip() if doc.meta.has_field("category") else ""
	if not category or not frappe.db.exists("Sub Category", sub_category):
		frappe.throw(_("Choose a sub category that belongs to the selected category."))
	parent = frappe.db.get_value("Sub Category", sub_category, "category")
	if parent != category:
		frappe.throw(_("Choose a sub category that belongs to the selected category."))
