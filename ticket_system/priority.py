"""Priority labels shown on service records.

The desk stores P1(Critical) through P4(Low). SLA and the impact/urgency
matrix still calculate with Critical, High, Medium, and Low.
"""

import re

import frappe

PRIORITY_OPTIONS = ("P1(Critical)", "P2(High)", "P3(Medium)", "P4(Low)")

_LEGACY = {
	"critical": "Critical",
	"p1": "Critical",
	"p1critical": "Critical",
	"high": "High",
	"p2": "High",
	"p2high": "High",
	"medium": "Medium",
	"normal": "Medium",
	"p3": "Medium",
	"p3medium": "Medium",
	"low": "Low",
	"p4": "Low",
	"p4low": "Low",
}

_CANONICAL = {
	"Critical": "P1(Critical)",
	"High": "P2(High)",
	"Medium": "P3(Medium)",
	"Low": "P4(Low)",
}

PRIORITY_FIELDS = {
	"Service Ticket": "priority",
	"Service Job": "priority",
	"Major Incident": "priority",
	"ITSM Problem": "priority",
	"Service Part Request": "priority",
	"ITSM Priority Matrix": "priority",
	"Service Request Type": "default_priority",
	"IT Service Settings": "default_email_ticket_priority",
	"Problem Incident": "priority",
}

# Fields that already have a default. Updated with the option list so the
# default stays inside the list.
_PRIORITY_DEFAULTS = {
	"Service Ticket": "priority",
	"Service Job": "priority",
	"Service Part Request": "priority",
	"Service Request Type": "default_priority",
	"IT Service Settings": "default_email_ticket_priority",
}


def to_legacy(value):
	text = str(value or "").strip()
	if not text:
		return ""
	return _LEGACY.get(_compact(text), text)


def to_canonical(value):
	text = str(value or "").strip()
	if not text:
		return ""
	legacy = _LEGACY.get(_compact(text))
	if not legacy:
		return text
	return _CANONICAL[legacy]


def normalize_doc_priority(doc, method=None):
	fieldname = PRIORITY_FIELDS.get(doc.doctype)
	if not fieldname or not doc.meta.has_field(fieldname):
		return
	current = doc.get(fieldname)
	canonical = to_canonical(current)
	if canonical and canonical != current:
		doc.set(fieldname, canonical)


def ensure_priority_options():
	"""Point every priority list at P1–P4. Validation is deferred until both the list and its default match."""
	options = "\n".join(PRIORITY_OPTIONS)
	for doctype, fieldname in PRIORITY_FIELDS.items():
		if doctype not in _SELECT_PRIORITY_FIELDS:
			continue
		_set_field_property(doctype, fieldname, "options", options, "Text")
	for doctype, fieldname in _PRIORITY_DEFAULTS.items():
		_set_field_property(doctype, fieldname, "default", "P3(Medium)", "Data")
	for doctype in _SELECT_PRIORITY_FIELDS:
		if frappe.db.exists("DocType", doctype):
			frappe.clear_cache(doctype=doctype)


def remap_stored_priorities():
	for doctype, fieldname in PRIORITY_FIELDS.items():
		if not frappe.db.exists("DocType", doctype):
			continue
		meta = frappe.get_meta(doctype)
		if not meta.has_field(fieldname):
			continue
		if meta.issingle:
			current = frappe.db.get_single_value(doctype, fieldname)
			canonical = to_canonical(current)
			if current and canonical != current:
				frappe.db.set_value(doctype, doctype, fieldname, canonical, update_modified=False)
			continue
		rows = frappe.get_all(doctype, filters={fieldname: ["is", "set"]}, fields=["name", fieldname], limit_page_length=0)
		for row in rows:
			current = row.get(fieldname)
			canonical = to_canonical(current)
			if current and canonical != current:
				frappe.db.set_value(doctype, row.name, fieldname, canonical, update_modified=False)


_SELECT_PRIORITY_FIELDS = (
	"Service Ticket",
	"Service Job",
	"Major Incident",
	"ITSM Problem",
	"Service Part Request",
	"ITSM Priority Matrix",
	"Service Request Type",
	"IT Service Settings",
)


def _set_field_property(doctype, fieldname, prop, value, property_type):
	if not frappe.db.exists("DocType", doctype):
		return
	meta = frappe.get_meta(doctype)
	if not meta.has_field(fieldname):
		return
	current = meta.get_field(fieldname).get(prop)
	if current == value:
		return
	from frappe.custom.doctype.property_setter.property_setter import make_property_setter

	make_property_setter(
		doctype,
		fieldname,
		prop,
		value,
		property_type,
		validate_fields_for_doctype=False,
	)


def install_priority_aliases():
	_patch_normalize()
	_patch_sla()


def _compact(value):
	return re.sub(r"[^a-z0-9]", "", str(value or "").strip().lower())


def _patch_normalize():
	try:
		from it_service_management.itsm.services import priority as priority_mod
	except Exception:
		return
	if getattr(priority_mod, "_ticket_system_priority_patched", False):
		return
	original = priority_mod.normalize_priority

	def normalize_priority(priority):
		return to_legacy(original(priority)) or "Medium"

	priority_mod.normalize_priority = normalize_priority
	priority_mod._ticket_system_priority_patched = True


def _patch_sla():
	try:
		from it_service_management.service_operations.services.sla import ServiceSLAEngine
	except Exception:
		return
	if getattr(ServiceSLAEngine, "_ticket_system_priority_patched", False):
		return
	original_init = ServiceSLAEngine.__init__

	def __init__(self, ticket):
		original_init(self, ticket)
		legacy = to_legacy(self.priority)
		if legacy:
			self.priority = legacy

	ServiceSLAEngine.__init__ = __init__
	ServiceSLAEngine._ticket_system_priority_patched = True
