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
    from ticket_system.itsm_install import after_install as itsm_after_install

    itsm_after_install()
    frappe.clear_cache()
    from frappe.website.utils import clear_cache

    clear_cache()


def after_migrate():
    from ticket_system.itsm_install import after_migrate as itsm_after_migrate
    from ticket_system.priority import ensure_priority_options, remap_stored_priorities

    ensure_priority_options()
    itsm_after_migrate()
    remap_stored_priorities()
    ensure_itsm_categories()
    remove_unregistered_user_category()
    ensure_managed_by_self_field()
    from ticket_system.permissions import ensure_customer_ticket_read

    ensure_customer_ticket_read()
    ensure_customers_for_customer_role()
    from ticket_system.service_operations.services.desk_mail import publish_customer_notices

    publish_customer_notices()
    ensure_status_mail_to_sender()
    disable_created_ticket_notification()
    backfill_ticket_user_type()


STATUS_NOTIFICATION = "Service Ticket - Status Changed"


def ensure_status_mail_to_sender():
    """Status changes must also reach the ticket's own email, which is the only way an
    unregistered sender hears about them."""
    if not frappe.db.exists("Notification", STATUS_NOTIFICATION):
        return
    notification = frappe.get_doc("Notification", STATUS_NOTIFICATION)
    if any(row.get("receiver_by_document_field") == "contact_email" for row in notification.recipients):
        return
    notification.append("recipients", {"receiver_by_document_field": "contact_email"})
    notification.save(ignore_permissions=True)
    frappe.db.commit()


def disable_created_ticket_notification():
    """The app queues the created email itself so acknowledgement can follow the Sent row."""
    name = "Service Ticket Email Acknowledgement"
    if not frappe.db.exists("Notification", name):
        return
    if not frappe.db.get_value("Notification", name, "enabled"):
        return
    frappe.db.set_value("Notification", name, "enabled", 0, update_modified=False)
    frappe.db.commit()


def backfill_ticket_user_type():
    """Fill Ticket User Type on tickets created before the field existed. Only blanks are touched."""
    if not frappe.db.exists("DocType", "Service Ticket"):
        return
    if not frappe.get_meta("Service Ticket").has_field("ticket_user_type"):
        return
    from ticket_system.service_operations.services.email import is_registered_email

    rows = frappe.get_all(
        "Service Ticket",
        filters={"ticket_user_type": ["in", ["", None]]},
        fields=["name", "customer", "contact_email", "reported_by", "source"],
        limit_page_length=0,
    )
    for row in rows:
        email = str(row.contact_email or row.reported_by or "").strip()
        if row.source == "Customer Portal" or row.customer:
            value = "Registered User"
        elif "@" in email:
            value = "Registered User" if is_registered_email(email) else "Unregistered User"
        else:
            continue
        frappe.db.set_value("Service Ticket", row.name, "ticket_user_type", value, update_modified=False)
    frappe.db.commit()


def ensure_managed_by_self_field():
    if not frappe.db.exists("DocType", "Service Ticket"):
        return
    if frappe.db.exists("Custom Field", "Service Ticket-managed_by_self"):
        return
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

    create_custom_fields(
        {
            "Service Ticket": [
                {
                    "fieldname": "managed_by_self",
                    "label": "I will manage this ticket",
                    "fieldtype": "Check",
                    "insert_after": "contact_mobile",
                    "default": "1",
                    "module": "Ticket System",
                }
            ]
        }
    )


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


def remove_unregistered_user_category():
    """Ticket User Type replaced the old "Unregistered User" category. Clear it from tickets and delete it."""
    name = "Unregistered User"
    if not frappe.db.exists("DocType", "Category") or not frappe.db.exists("Category", name):
        return
    if frappe.db.exists("DocType", "Service Ticket"):
        frappe.db.set_value("Service Ticket", {"category": name}, "category", None, update_modified=False)
    frappe.delete_doc("Category", name, ignore_permissions=True, force=True)
    frappe.db.commit()


def get_home_page(user=None):
    return "ticket"


def _set_single(doctype, fieldname, value):
    if not frappe.db.exists("DocType", doctype):
        return
    if not frappe.get_meta(doctype).has_field(fieldname):
        return
    frappe.db.set_single_value(doctype, fieldname, value)
