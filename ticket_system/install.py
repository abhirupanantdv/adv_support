import json
from pathlib import Path

import frappe

from ticket_system.portal_customer import ensure_customers_for_customer_role

# Standard ITSM classification for Service Ticket.
ITSM_CATEGORIES = {
    "Hardware": ["Desktop", "Laptop", "Server", "Monitor", "Peripheral", "Storage"],
    "Software": ["Installation", "License", "Update", "Error", "Configuration"],
    "Network": ["Connectivity", "Wi-Fi", "VPN", "Cabling", "Internet"],
    "Application": ["Login", "Performance", "Data Error", "New Requirement", "Report"],
    "Printer": ["Paper Jam", "Print Quality", "Offline", "Toner", "Driver"],
    "Access": ["Password Reset", "New Account", "Permission Change", "Account Locked"],
    "Email": ["Cannot Send", "Cannot Receive", "Mailbox", "Spam"],
    "Security": ["Malware", "Phishing", "Unauthorized Access", "Data Loss"],
    "Infrastructure": ["Power", "Server Down", "Backup", "Storage"],
}

ITSM_CATEGORY_DESCRIPTIONS = {
    "Hardware": "Desktops, laptops, servers, monitors, and other equipment.",
    "Software": "Installs, licenses, updates, errors, and configuration.",
    "Network": "Connectivity, Wi-Fi, VPN, cabling, and internet access.",
    "Application": "Logins, performance, data errors, new requirements, and reports.",
    "Printer": "Paper jams, print quality, offline printers, toner, and drivers.",
    "Access": "Password resets, new accounts, permission changes, and locked accounts.",
    "Email": "Sending, receiving, mailboxes, and spam.",
    "Security": "Malware, phishing, unauthorized access, and data loss.",
    "Infrastructure": "Power, servers, backups, and storage.",
}


def after_install():
    """Make /ticket the site home on the host this site already uses."""
    _set_single("Website Settings", "home_page", "ticket")
    _set_single("Portal Settings", "default_portal_home", "ticket")
    _set_single("System Settings", "default_app", "ticket_system")
    ensure_itsm_categories()
    sync_service_ticket_customizations()
    frappe.clear_cache()
    from frappe.website.utils import clear_cache

    clear_cache()


def after_migrate():
    ensure_itsm_categories()
    sync_service_ticket_customizations()
    ensure_customers_for_customer_role()


def sync_service_ticket_customizations():
    """Apply Service Ticket custom fields and property setters if Service Ticket exists."""
    if not frappe.db.exists("DocType", "Service Ticket"):
        return
    fixtures_dir = Path(__file__).resolve().parent / "fixtures"
    cf_meta = frappe.get_meta("Custom Field")
    ps_meta = frappe.get_meta("Property Setter")
    for filename in ("custom_field.json", "property_setter.json"):
        path = fixtures_dir / filename
        if not path.exists():
            continue
        records = json.loads(path.read_text(encoding="utf-8"))
        for record in records:
            doctype = record.get("doctype")
            name = record.get("name")
            if not doctype or not name:
                continue
            if doctype == "Custom Field":
                dt = record.get("dt")
                fieldname = record.get("fieldname")
                if not dt or not fieldname or not frappe.db.exists("DocType", dt):
                    continue
                if frappe.db.exists("Custom Field", {"dt": dt, "fieldname": fieldname}):
                    continue
                payload = {
                    k: v
                    for k, v in record.items()
                    if k == "doctype" or (k != "name" and cf_meta.has_field(k))
                }
                frappe.get_doc(payload).insert(ignore_permissions=True)
            elif doctype == "Property Setter":
                doc_type = record.get("doc_type")
                if not doc_type or not frappe.db.exists("DocType", doc_type):
                    continue
                if frappe.db.exists("Property Setter", name):
                    continue
                payload = {
                    k: v
                    for k, v in record.items()
                    if k == "doctype" or (k != "name" and ps_meta.has_field(k))
                }
                frappe.get_doc(payload).insert(ignore_permissions=True)
    frappe.db.commit()


def ensure_itsm_categories():
    if not frappe.db.exists("DocType", "Category") or not frappe.db.exists("DocType", "Sub Category"):
        return
    has_description = frappe.get_meta("Category").has_field("description")
    for category_name, sub_names in ITSM_CATEGORIES.items():
        description = ITSM_CATEGORY_DESCRIPTIONS.get(category_name, "") if has_description else ""
        if not frappe.db.exists("Category", category_name):
            frappe.get_doc(
                {"doctype": "Category", "category_name": category_name, "description": description}
            ).insert(ignore_permissions=True)
        elif description and not (frappe.db.get_value("Category", category_name, "description") or "").strip():
            frappe.db.set_value("Category", category_name, "description", description, update_modified=False)
        for sub_name in sub_names:
            sub_id = f"{category_name}-{sub_name}"
            if frappe.db.exists("Sub Category", sub_id):
                continue
            frappe.get_doc(
                {
                    "doctype": "Sub Category",
                    "sub_category_name": sub_name,
                    "category": category_name,
                }
            ).insert(ignore_permissions=True)
    frappe.db.commit()


def get_home_page(user=None):
    return "ticket"


def _set_single(doctype, fieldname, value):
    if not frappe.db.exists("DocType", doctype):
        return
    if not frappe.get_meta(doctype).has_field(fieldname):
        return
    frappe.db.set_single_value(doctype, fieldname, value)
