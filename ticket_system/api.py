import json
import re
from pathlib import Path

import frappe
from frappe import _
from frappe.query_builder import Criterion
from frappe.query_builder.functions import Lower
from frappe.utils.file_manager import save_file

DOCTYPES_PATH = Path(__file__).resolve().parent.parent / "config" / "doctypes.json"
DOCTYPE_KEYS = ("ticket", "customer", "site", "contact", "equipment", "file")

TICKET_FIELDS = [
    "name",
    "subject",
    "customer",
    "customer_site",
    "contact_person",
    "contact_email",
    "contact_mobile",
    "customer_equipment",
    "ticket_type",
    "category",
    "sub_category",
    "impact",
    "priority",
    "status",
    "description",
    "creation",
    "modified",
    "reported_datetime",
]

PRIORITY_FALLBACK = ["Critical", "High", "Medium", "Low"]
TICKET_NAME = re.compile(r"^ST-\d{4}-\d+$")
FILE_NAME = re.compile(r"^[\w.-]+$")


def _doctypes():
    try:
        data = json.loads(DOCTYPES_PATH.read_text(encoding="utf-8"))
    except OSError:
        frappe.throw(_("Doctype library was not found at {0}.").format(DOCTYPES_PATH))
    except json.JSONDecodeError:
        frappe.throw(_("Doctype library at {0} is not valid JSON.").format(DOCTYPES_PATH))
    if not isinstance(data, dict):
        frappe.throw(_("Doctype library at {0} must be a JSON object.").format(DOCTYPES_PATH))
    names = {}
    for key in DOCTYPE_KEYS:
        value = str(data.get(key) or "").strip()
        if not value:
            frappe.throw(_("Doctype library is missing {0}.").format(key))
        names[key] = value
    return names


def check_app_permission():
    if frappe.session.user == "Guest":
        return False
    if "System Manager" in frappe.get_roles():
        return True
    ticket = _doctypes()["ticket"]
    if not frappe.db.exists("DocType", ticket):
        return False
    return bool(frappe.has_permission(ticket, "read"))


def _portal_customer():
    return customer_for_account(frappe.session.user)


def account_users(customer):
    customer = str(customer or "").strip()
    if not customer:
        return []
    names = _doctypes()
    found = []

    def add(user):
        user = str(user or "").strip()
        if not user or user in {"Guest", "Administrator"} or user in found:
            return
        if not frappe.db.exists("User", user):
            user = frappe.db.get_value("User", {"email": user}, "name") or ""
        if not user or user in found:
            return
        if frappe.db.get_value("User", user, "enabled"):
            found.append(user)

    customer_doctype = names["customer"]
    if frappe.db.exists("DocType", "Portal User"):
        for user in frappe.get_all(
            "Portal User",
            filters={"parent": customer, "parenttype": customer_doctype},
            pluck="user",
            limit_page_length=100,
        ):
            add(user)

    contact_doctype = names["contact"]
    if frappe.db.exists("DocType", "Dynamic Link") and frappe.db.exists("DocType", contact_doctype):
        contacts = frappe.get_all(
            "Dynamic Link",
            filters={"parenttype": contact_doctype, "link_doctype": customer_doctype, "link_name": customer},
            pluck="parent",
            limit_page_length=100,
        )
        if contacts:
            for row in frappe.get_all(
                contact_doctype,
                filters={"name": ["in", contacts]},
                fields=["user", "email_id"],
                limit_page_length=100,
            ):
                add(row.user)
                add(row.email_id)

    if frappe.db.exists("DocType", customer_doctype) and frappe.get_meta(customer_doctype).has_field("email_id"):
        add(frappe.db.get_value(customer_doctype, customer, "email_id"))

    ticket_doctype = names["ticket"]
    if frappe.db.exists("DocType", ticket_doctype):
        meta = frappe.get_meta(ticket_doctype)
        if meta.has_field("customer") and meta.has_field("contact_email"):
            for email in frappe.get_all(
                ticket_doctype,
                filters={"customer": customer},
                pluck="contact_email",
                limit_page_length=200,
            ):
                add(email)
    return found


def customer_for_account(user):
    if not user or user == "Guest":
        return ""
    names = _doctypes()
    customer_doctype = names["customer"]
    ids = _account_ids(user)
    emails = _portal_emails(ids)

    found = _customer_from_portal_user(ids, customer_doctype)
    if found:
        return found
    found = _customer_by_email(customer_doctype, emails)
    if found:
        return found

    contacts = _portal_contacts(ids, emails, names["contact"])
    customers = set()
    for contact in contacts:
        found = _customer_from_primary_contact(customer_doctype, contact)
        if not found:
            found = _customer_from_contact_link(names["contact"], contact, customer_doctype)
        if found:
            customers.add(found)
    if len(customers) == 1:
        return customers.pop()
    if customers:
        return ""
    return _customer_from_ticket_email(ids, customer_doctype, names["ticket"])


def _account_ids(user):
    ids = []

    def add(value):
        text = str(value or "").strip()
        if not text or any(text.lower() == existing.lower() for existing in ids):
            return
        ids.append(text)

    add(user)
    if not user or user == "Guest" or not frappe.db.exists("DocType", "User"):
        return ids

    meta = frappe.get_meta("User")
    name = user if frappe.db.exists("User", user) else ""
    if not name and meta.has_field("username"):
        name = frappe.db.get_value("User", {"username": user}, "name") or ""
    if not name and meta.has_field("email") and "@" in user:
        name = frappe.db.get_value("User", {"email": user}, "name") or ""
    if not name:
        return ids

    add(name)
    fields = [field for field in ("email", "username") if meta.has_field(field)]
    if not fields:
        return ids
    values = frappe.db.get_value("User", name, fields)
    if values is None:
        return ids
    if len(fields) == 1:
        values = (values,)
    for value in values:
        add(value)
    return ids


def _portal_emails(ids):
    return [item for item in ids if "@" in item]


def _customer_from_portal_user(ids, customer_doctype):
    if not ids or not frappe.db.exists("DocType", "Portal User"):
        return ""
    meta = frappe.get_meta("Portal User")
    if not meta.istable or not meta.has_field("user"):
        return ""
    if not frappe.db.exists("DocType", customer_doctype):
        return ""
    lowered = tuple(dict.fromkeys(item.lower() for item in ids))
    rows = frappe.db.sql(
        """
        select parent
        from `tabPortal User`
        where parenttype = %s and lower(`user`) in %s
        limit 2
        """,
        (customer_doctype, lowered),
    )
    found = rows[0][0] if len(rows) == 1 else ""
    if found and frappe.db.exists(customer_doctype, found):
        return found
    return ""


def _customer_by_email(customer_doctype, emails):
    if not emails or not frappe.db.exists("DocType", customer_doctype):
        return ""
    if not frappe.get_meta(customer_doctype).has_field("email_id"):
        return ""
    customer = frappe.qb.DocType(customer_doctype)
    matches = (
        frappe.qb.from_(customer)
        .select(customer.name)
        .where(Lower(customer.email_id).isin([email.lower() for email in emails]))
        .limit(2)
        .run(pluck=True)
    )
    return matches[0] if len(matches) == 1 else ""


def _customer_from_ticket_email(ids, customer_doctype, ticket_doctype):
    emails = _portal_emails(ids)
    if not emails or not frappe.db.exists("DocType", ticket_doctype):
        return ""
    meta = frappe.get_meta(ticket_doctype)
    if not meta.has_field("customer") or not meta.has_field("contact_email"):
        return ""
    ticket = frappe.qb.DocType(ticket_doctype)
    matches = (
        frappe.qb.from_(ticket)
        .select(ticket.customer)
        .distinct()
        .where(
            Lower(ticket.contact_email).isin([email.lower() for email in emails])
            & (ticket.customer != "")
        )
        .limit(2)
        .run(pluck=True)
    )
    found = matches[0] if len(matches) == 1 else ""
    if found and frappe.db.exists(customer_doctype, found):
        return found
    return ""


def _portal_contacts(ids, emails, contact_doctype):
    if not frappe.db.exists("DocType", contact_doctype):
        return []
    meta = frappe.get_meta(contact_doctype)
    contact = frappe.qb.DocType(contact_doctype)
    query = frappe.qb.from_(contact).select(contact.name).distinct()
    lowered_ids = [item.lower() for item in ids]
    lowered_emails = [item.lower() for item in emails]
    conditions = []
    if lowered_ids and meta.has_field("user"):
        conditions.append(Lower(contact.user).isin(lowered_ids))
    if lowered_emails and meta.has_field("email_id"):
        conditions.append(Lower(contact.email_id).isin(lowered_emails))
    if lowered_emails and frappe.db.exists("DocType", "Contact Email"):
        contact_email = frappe.qb.DocType("Contact Email")
        query = query.left_join(contact_email).on(
            (contact_email.parent == contact.name) & (contact_email.parenttype == contact_doctype)
        )
        conditions.append(Lower(contact_email.email_id).isin(lowered_emails))
    if not conditions:
        return []
    return query.where(Criterion.any(conditions)).run(pluck=True)


def _customer_from_primary_contact(customer_doctype, contact):
    if not frappe.db.exists("DocType", customer_doctype):
        return ""
    if not frappe.get_meta(customer_doctype).has_field("customer_primary_contact"):
        return ""
    matches = frappe.get_all(
        customer_doctype,
        filters={"customer_primary_contact": contact},
        pluck="name",
        limit_page_length=2,
    )
    return matches[0] if len(matches) == 1 else ""


def _customer_from_contact_link(contact_doctype, contact, customer_doctype):
    if not frappe.db.exists("DocType", "Dynamic Link") or not frappe.db.exists("DocType", customer_doctype):
        return ""
    matches = frappe.get_all(
        "Dynamic Link",
        filters={"parent": contact, "parenttype": contact_doctype, "link_doctype": customer_doctype},
        pluck="link_name",
        limit_page_length=2,
    )
    found = matches[0] if len(matches) == 1 else ""
    if found and frappe.db.exists(customer_doctype, found):
        return found
    return ""


def _portal_user_email():
    user = frappe.session.user
    if not user or user == "Guest":
        return ""
    emails = _portal_emails(_account_ids(user))
    return emails[0] if emails else ""


@frappe.whitelist()
def portal_customer():
    if not frappe.session.user or frappe.session.user == "Guest":
        frappe.throw(_("Sign in to continue."), frappe.PermissionError)
    return _portal_customer()


@frappe.whitelist()
def get_options():
    meta = _ticket_meta()
    warnings = []

    def load(label, loader):
        try:
            return loader()
        except Exception:
            warnings.append(_("Could not load {0}.").format(label))
            return []

    return {
        "customers": [],
        "sites": [],
        "contacts": [],
        "equipment": [],
        "ticketTypes": load("ticket types", lambda: _choice_options(meta, "ticket_type")),
        "ticketCategories": load("ticket categories", _ticket_categories),
        "subCategories": load("sub categories", _sub_categories),
        "impacts": load("impacts", lambda: _choice_options(meta, "impact")),
        "priorities": load("priorities", lambda: _choice_or_fallback(meta, "priority", PRIORITY_FALLBACK)),
        "statuses": load("statuses", lambda: _choice_options(meta, "status")),
        "warnings": " ".join(str(item) for item in warnings),
    }


@frappe.whitelist()
def get_tickets():
    meta = _ticket_meta()
    customer = _portal_customer()
    if not customer:
        frappe.throw(_("This account is not linked to a customer."), frappe.PermissionError)
    fields = _present_fields(meta, TICKET_FIELDS)
    rows = frappe.get_list(
        _doctypes()["ticket"],
        fields=fields,
        filters={"customer": customer},
        order_by="modified desc",
        limit_page_length=100,
    )
    names = [row.name for row in rows]
    files = _files_for(names)
    labels = _sub_category_labels([row.get("sub_category") for row in rows])
    comments = _comments_for(names)
    return {"tickets": [_map_ticket(row, files.get(row.name, []), labels, comments.get(row.name, [])) for row in rows]}


@frappe.whitelist()
def create_ticket():
    meta = _ticket_meta()
    data = _request_data()
    subject = str(data.get("subject") or "").strip()
    customer = _portal_customer()
    if not subject:
        frappe.throw(_("Add a subject."))
    if not customer:
        frappe.throw(_("This account is not linked to a customer."), frappe.PermissionError)

    payload = {"doctype": _doctypes()["ticket"], "customer": customer, "subject": subject}
    series = "ST-.YYYY.-.#####"
    series_field = meta.get_field("naming_series")
    if series_field:
        allowed = _lines(series_field.options)
        if not allowed or series in allowed:
            payload["naming_series"] = series

    _assign(payload, meta, "customer_site", data.get("customerSite"))
    _assign(payload, meta, "contact_person", data.get("contactPerson"))
    _assign(payload, meta, "contact_email", _portal_user_email())
    _assign(payload, meta, "contact_mobile", data.get("contactMobile"))
    _assign(payload, meta, "customer_equipment", data.get("customerEquipment"))
    _assign_choice(payload, meta, "ticket_type", data.get("ticketType"), "ticket type")
    category = _assign_master(payload, meta, "category", data.get("category"), "Category", "category")
    _assign_sub_category(payload, meta, category, data.get("subCategory"))
    _assign_choice(payload, meta, "impact", data.get("impact"), "impact")
    _assign_choice(payload, meta, "priority", data.get("priority"), "priority")

    description = str(data.get("description") or "").strip()
    if description and meta.has_field("description"):
        payload["description"] = _to_html(description)

    doc = frappe.get_doc(payload)
    doc.insert()
    labels = _sub_category_labels([doc.get("sub_category")])
    return {"ticket": _map_ticket(doc.as_dict(), [], labels), "warning": ""}


@frappe.whitelist(methods=["POST"])
def reply_ticket():
    data = _request_data()
    ticket = str(data.get("ticket") or "").strip()
    text = str(data.get("message") or "").strip()
    if not TICKET_NAME.match(ticket):
        frappe.throw(_("Unknown ticket."))
    ticket_doctype = _doctypes()["ticket"]
    if not frappe.db.exists(ticket_doctype, ticket):
        frappe.throw(_("Ticket not found"), frappe.DoesNotExistError)
    if frappe.db.get_value(ticket_doctype, ticket, "customer") != _portal_customer():
        frappe.throw(_("You cannot update this ticket."), frappe.PermissionError)
    images = _reply_images(ticket_doctype, ticket, data.get("images"))
    if not text and not images:
        frappe.throw(_("Write a reply."))

    user = frappe.session.user
    full_name = frappe.db.get_value("User", user, "full_name") or user
    frappe.flags.skip_ticket_reply_email = True
    try:
        frappe.get_doc(
            {
                "doctype": "Comment",
                "comment_type": "Comment",
                "reference_doctype": ticket_doctype,
                "reference_name": ticket,
                "comment_email": user,
                "comment_by": full_name,
                "content": _reply_html(text, images),
            }
        ).insert(ignore_permissions=True)
    finally:
        frappe.flags.skip_ticket_reply_email = False

    doc = frappe.get_doc(ticket_doctype, ticket)
    labels = _sub_category_labels([doc.get("sub_category")])
    files = _files_for([doc.name])
    comments = _comments_for([doc.name])
    return {"ticket": _map_ticket(doc.as_dict(), files.get(doc.name, []), labels, comments.get(doc.name, []))}


@frappe.whitelist()
def get_notifications():
    user = frappe.session.user
    if not user or user == "Guest":
        frappe.throw(_("Sign in to continue."), frappe.PermissionError)
    ticket = _doctypes()["ticket"]
    filters = {"for_user": user, "document_type": ticket, "read": 0}
    customer = _portal_customer()
    if customer:
        names = frappe.get_all(ticket, filters={"customer": customer}, pluck="name", limit_page_length=500)
        if not names:
            return {"unread": 0, "notifications": []}
        filters["document_name"] = ["in", names]
    rows = frappe.get_all(
        "Notification Log",
        filters=filters,
        fields=["name", "title", "description", "document_name", "read", "creation"],
        order_by="creation desc",
        limit_page_length=20,
    )
    unread = frappe.db.count("Notification Log", filters)
    return {
        "unread": unread,
        "notifications": [
            {
                "id": row.name,
                "title": _plain(row.title) or row.document_name or "",
                "text": _plain(row.description),
                "ticket": row.document_name or "",
                "read": bool(row.read),
                "at": _to_iso(row.creation),
            }
            for row in rows
        ],
    }


@frappe.whitelist(methods=["POST"])
def mark_notification_read():
    user = frappe.session.user
    if not user or user == "Guest":
        frappe.throw(_("Sign in to continue."), frappe.PermissionError)
    data = _request_data()
    name = str(data.get("name") or "").strip()
    if not name or not frappe.db.exists("Notification Log", {"name": name, "for_user": user}):
        frappe.throw(_("Notification not found"), frappe.DoesNotExistError)
    frappe.db.set_value("Notification Log", name, "read", 1, update_modified=False)
    return {"ok": True}


@frappe.whitelist()
def upload_ticket_file():
    ticket = str(frappe.form_dict.get("ticket") or "").strip()
    if not TICKET_NAME.match(ticket):
        frappe.throw(_("Unknown ticket."))
    ticket_doctype = _doctypes()["ticket"]
    if not frappe.db.exists(ticket_doctype, ticket):
        frappe.throw(_("Ticket not found"), frappe.DoesNotExistError)
    owner = frappe.db.get_value(ticket_doctype, ticket, "customer")
    if owner != _portal_customer() and not frappe.has_permission(ticket_doctype, "write", doc=ticket):
        frappe.throw(_("You cannot update this ticket."), frappe.PermissionError)

    uploaded = frappe.request.files.get("file") if frappe.request else None
    if not uploaded:
        frappe.throw(_("Add a photo or a video."))
    filename = uploaded.filename or "attachment"
    mime = (uploaded.content_type or "").split(";")[0].strip()
    content = uploaded.read()
    kind = _media_kind(filename, mime)
    if not kind:
        frappe.throw(_("Add a photo or a video."))
    if not content:
        frappe.throw(_("The file is empty."))
    limit = 25 * 1024 * 1024 if kind == "video" else 10 * 1024 * 1024
    if len(content) > limit:
        frappe.throw(_("Each video must be under 25 MB.") if kind == "video" else _("Each photo must be under 10 MB."))

    safe_name = _safe_filename(filename, mime or ("video/mp4" if kind == "video" else "image/jpeg"))
    file_doc = save_file(safe_name, content, ticket_doctype, ticket, is_private=1)
    mapped = _map_file(file_doc.as_dict())
    if not mapped:
        frappe.throw(_("Attachment could not be saved."))
    return {"file": mapped}


def _ticket_meta():
    ticket = _doctypes()["ticket"]
    if not frappe.db.exists("DocType", ticket):
        frappe.throw(_("{0} is not set up on this site.").format(ticket))
    if not frappe.has_permission(ticket, "read"):
        frappe.throw(_("You cannot view service tickets."), frappe.PermissionError)
    return frappe.get_meta(ticket)


def _request_data():
    if frappe.request and frappe.request.is_json:
        data = frappe.request.get_json(silent=True)
        if isinstance(data, dict):
            return data
    return frappe.form_dict or {}


def _present_fields(meta, wanted):
    available = {field.fieldname for field in meta.fields}
    available.update({"name", "creation", "modified", "owner"})
    return [field for field in wanted if field in available] or ["name"]


def _category_rows():
    if not frappe.db.exists("DocType", "Category") or not frappe.has_permission("Category", "read"):
        return []
    fields = ["name"]
    if frappe.get_meta("Category").has_field("description"):
        fields.append("description")
    rows = frappe.get_list("Category", fields=fields, order_by="name asc", limit_page_length=200)
    return [
        {
            "name": row.name,
            "label": row.name,
            "description": (row.get("description") or "").strip(),
        }
        for row in rows
    ]


def _ticket_categories():
    return _category_rows()


def _sub_categories():
    if not frappe.db.exists("DocType", "Sub Category") or not frappe.has_permission("Sub Category", "read"):
        return []
    descriptions = {row["name"]: row["description"] for row in _category_rows()}
    rows = frappe.get_list(
        "Sub Category",
        fields=["name", "sub_category_name", "category"],
        order_by="sub_category_name asc",
        limit_page_length=500,
    )
    return [
        {
            "name": row.name,
            "label": row.sub_category_name or row.name,
            "category": row.category or "",
            "description": descriptions.get(row.category) or "",
        }
        for row in rows
    ]


def _sub_category_labels(names):
    wanted = []
    for name in names:
        text = str(name or "").strip()
        if text and text not in wanted:
            wanted.append(text)
    if not wanted or not frappe.db.exists("DocType", "Sub Category"):
        return {}
    rows = frappe.get_all(
        "Sub Category",
        filters={"name": ["in", wanted]},
        fields=["name", "sub_category_name"],
        limit_page_length=len(wanted),
    )
    return {row.name: row.sub_category_name or row.name for row in rows}


def _choice_options(meta, fieldname):
    field = meta.get_field(fieldname)
    if not field:
        return []
    if field.fieldtype == "Link" and field.options:
        rows = _link_rows(field.options, ["name"], "name asc", lambda row: row.name, limit=200)
        return [row["name"] for row in rows]
    if field.fieldtype == "Select":
        return _lines(field.options)
    return []


def _choice_or_fallback(meta, fieldname, fallback):
    field = meta.get_field(fieldname)
    if not field:
        return list(fallback)
    choices = _choice_options(meta, fieldname)
    if field.fieldtype == "Link":
        return choices
    return choices or list(fallback)


def _order(meta, order_by):
    parts = str(order_by or "name asc").split()
    field = parts[0]
    direction = "desc" if len(parts) > 1 and parts[1].lower() == "desc" else "asc"
    if field != "name" and not meta.has_field(field):
        field = "name"
    return f"{field} {direction}"


def _lines(options):
    return [line.strip() for line in str(options or "").split("\n") if line.strip()]


def _assign_master(payload, meta, fieldname, value, doctype, label):
    text = str(value or "").strip()
    if not text or not meta.has_field(fieldname):
        return ""
    if not frappe.db.exists(doctype, text):
        frappe.throw(_("Choose a {0} from the list.").format(label))
    payload[fieldname] = text
    return text


def _assign_sub_category(payload, meta, category, value):
    text = str(value or "").strip()
    if not text or not meta.has_field("sub_category"):
        return
    parent = frappe.db.get_value("Sub Category", text, "category") if frappe.db.exists("Sub Category", text) else ""
    if not category or parent != category:
        frappe.throw(_("Choose a sub category from the list."))
    payload["sub_category"] = text


def _assign(payload, meta, fieldname, value):
    text = str(value or "").strip()
    if text and meta.has_field(fieldname):
        payload[fieldname] = text


def _assign_choice(payload, meta, fieldname, value, label):
    text = str(value or "").strip()
    if not text or not meta.has_field(fieldname):
        return
    allowed = _choice_options(meta, fieldname)
    if allowed and text not in allowed:
        frappe.throw(_("Choose a {0} from the list.").format(label))
    payload[fieldname] = text


def _link_rows(doctype, fields, order_by, label, limit=100, extra=None):
    if not frappe.db.exists("DocType", doctype) or not frappe.has_permission(doctype, "read"):
        return []
    meta = frappe.get_meta(doctype)
    present = _present_fields(meta, fields)
    rows = frappe.get_list(doctype, fields=present, order_by=_order(meta, order_by), limit_page_length=limit)
    result = []
    for row in rows:
        item = {"name": row.name, "label": label(row)}
        if extra:
            item.update(extra(row))
        result.append(item)
    return result


def _equipment_rows():
    doctype = _doctypes()["equipment"]
    if not frappe.db.exists("DocType", doctype) or not frappe.has_permission(doctype, "read"):
        return []
    meta = frappe.get_meta(doctype)
    fields = _present_fields(meta, ["name", "customer", "item_name", "serial_no", "equipment_id"])
    rows = frappe.get_list(doctype, fields=fields, limit_page_length=100)
    result = []
    for row in rows:
        item_name = row.get("item_name") or ""
        result.append(
            {
                "name": row.name,
                "customer": row.get("customer") or "",
                "label": " · ".join(part for part in (row.name, item_name) if part),
            }
        )
    return result


def _comments_for(names):
    grouped = {}
    if not names or not frappe.db.exists("DocType", "Comment"):
        return grouped
    ticket = _doctypes()["ticket"]
    try:
        rows = frappe.get_all(
            "Comment",
            filters={
                "reference_doctype": ticket,
                "reference_name": ["in", names],
                "comment_type": "Comment",
            },
            fields=["name", "content", "creation", "comment_by", "comment_email", "reference_name", "owner"],
            order_by="creation asc",
            limit_page_length=500,
        )
    except Exception:
        return grouped
    allowed = set(names)
    for row in rows:
        if row.reference_name not in allowed or not str(row.get("comment_by") or "").strip():
            continue
        grouped.setdefault(row.reference_name, []).append(row)
    return grouped


def _files_for(names):
    grouped = {}
    doctypes = _doctypes()
    if not names or not frappe.db.exists("DocType", doctypes["file"]):
        return grouped
    try:
        rows = frappe.get_all(
            doctypes["file"],
            filters={"attached_to_doctype": doctypes["ticket"], "attached_to_name": ["in", names]},
            fields=["name", "file_name", "file_url", "attached_to_name"],
            limit_page_length=500,
        )
    except Exception:
        return grouped
    allowed = set(names)
    for row in rows:
        if row.attached_to_name not in allowed:
            continue
        grouped.setdefault(row.attached_to_name, []).append(row)
    return grouped


def _map_ticket(doc, files, sub_labels=None, comments=None):
    description = _plain(doc.get("description"))
    created = _to_iso(doc.get("reported_datetime") or doc.get("creation"))
    updated = _to_iso(doc.get("modified") or doc.get("reported_datetime") or doc.get("creation"))
    subject = doc.get("subject") or doc.get("name")
    sub_name = doc.get("sub_category") or ""
    sub_labels = sub_labels or {}
    return {
        "id": doc.get("name"),
        "subject": subject,
        "customer": doc.get("customer") or "",
        "customerSite": doc.get("customer_site") or "",
        "contactPerson": doc.get("contact_person") or "",
        "contactEmail": doc.get("contact_email") or "",
        "contactMobile": doc.get("contact_mobile") or "",
        "customerEquipment": doc.get("customer_equipment") or "",
        "ticketType": doc.get("ticket_type") or "",
        "category": doc.get("category") or "",
        "subCategory": sub_name,
        "subCategoryLabel": sub_labels.get(sub_name) or sub_name,
        "impact": doc.get("impact") or "",
        "priority": doc.get("priority") or "",
        "status": doc.get("status") or "",
        "erpStatus": doc.get("status") or "",
        "description": description,
        "createdAt": created,
        "updatedAt": updated,
        "attachments": _ticket_attachments(files, comments),
        "messages": _thread_messages(comments),
    }


def _thread_messages(comments):
    portal_user = str(frappe.session.user or "").strip().lower()
    pending = []
    images = []
    for comment in comments or []:
        if not str(comment.get("comment_by") or "").strip():
            continue
        text, comment_images = _split_comment(comment.get("content"))
        if not text and not comment_images:
            continue
        owner = str(comment.get("owner") or "").strip().lower()
        email = str(comment.get("comment_email") or "").strip().lower()
        mine = bool(portal_user) and (owner == portal_user or email == portal_user)
        pending.append((comment, text, comment_images, mine))
        images.extend(comment_images)
    by_url = _image_files(images)
    messages = []
    for comment, text, comment_images, mine in pending:
        messages.append(
            {
                "id": comment.get("name"),
                "from": "you" if mine else "support",
                "author": "" if mine else str(comment.get("comment_by") or "").strip(),
                "text": text,
                "images": [_image_payload(image, by_url) for image in comment_images],
                "at": _to_iso(comment.get("creation")),
            }
        )
    return messages


def _ticket_attachments(files, comments):
    used = set()
    for comment in comments or []:
        _text, images = _split_comment(comment.get("content"))
        used.update(image["url"] for image in images)
    return [item for item in (_map_file(file) for file in files or []) if item and item["url"] not in used]


def _reply_images(ticket_doctype, ticket, raw):
    items = raw or []
    if isinstance(items, str):
        items = [part.strip() for part in items.split(",") if part.strip()]
    if not isinstance(items, (list, tuple)):
        frappe.throw(_("Add a photo."))
    if len(items) > 4:
        frappe.throw(_("You can add up to 4 photos."))
    saved = []
    seen = set()
    user = frappe.session.user
    for item in items:
        name = str(item or "").strip()
        if not name or name in seen or not FILE_NAME.match(name):
            frappe.throw(_("Add a photo."))
        seen.add(name)
        row = frappe.db.get_value(
            "File",
            name,
            ["name", "file_name", "file_url", "attached_to_doctype", "attached_to_name", "owner"],
            as_dict=True,
        )
        if (
            not row
            or row.attached_to_doctype != ticket_doctype
            or row.attached_to_name != ticket
            or str(row.owner or "") != user
            or _media_kind(row.file_name, "") != "image"
        ):
            frappe.throw(_("Add a photo."))
        url = str(row.file_url or "")
        if not _local_file_url(url):
            frappe.throw(_("Add a photo."))
        saved.append(row)
    return saved


def _reply_html(text, images):
    parts = [_to_html(text)] if text else []
    for row in images:
        parts.append(
            f'<p><img src="{_escape_html(row.file_url)}" alt="{_escape_html(row.file_name or "Photo")}"></p>'
        )
    return "".join(parts)


_MEDIA_TAG = re.compile(r"<(img|video)\b[^>]*>", re.I)
_IMG_ATTR = re.compile(r"""\b(src|alt)\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.I)


def _split_comment(html):
    images = []

    def repl(match):
        kind = "video" if match.group(1).lower() == "video" else "image"
        attrs = {}
        for attr in _IMG_ATTR.finditer(match.group(0)):
            attrs[attr.group(1).lower()] = attr.group(2) if attr.group(2) is not None else attr.group(3)
        url = _local_file_url(attrs.get("src") or "")
        if not url:
            return match.group(0)
        name = _unescape_html(attrs.get("alt") or "").strip() or ("Video" if kind == "video" else "Photo")
        images.append({"url": url, "name": name, "kind": kind})
        return ""

    without = _MEDIA_TAG.sub(repl, str(html or ""))
    return _plain(without), images


def _image_files(images):
    urls = list({image["url"] for image in images if image.get("url")})
    if not urls:
        return {}
    try:
        rows = frappe.get_all(
            "File",
            filters={"file_url": ["in", urls]},
            fields=["name", "file_name", "file_url"],
            limit_page_length=len(urls),
        )
    except Exception:
        return {}
    return {row.file_url: row for row in rows}


def _image_payload(image, by_url):
    row = by_url.get(image["url"])
    name = (row.file_name if row else "") or image["name"]
    kind = image.get("kind") or _media_kind(name, "") or "image"
    return {
        "id": row.name if row else "",
        "url": image["url"],
        "name": name,
        "kind": kind,
    }


def _local_file_url(url):
    text = _unescape_html(url).strip()
    if not text.startswith("/") or text.startswith("//") or ".." in text:
        return ""
    path = text.split("?", 1)[0].split("#", 1)[0]
    if not re.match(r"^/(?:private/)?files/.+", path):
        return ""
    return path


def _unescape_html(value):
    return (
        str(value)
        .replace("&quot;", '"')
        .replace("&#39;", "'")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&amp;", "&")
    )


def _map_file(file):
    filename = file.get("file_name") or file.get("name") or ""
    kind = _media_kind(filename, "")
    file_url = file.get("file_url") or ""
    if not file.get("name") or not kind or not str(file_url).startswith("/"):
        return None
    return {
        "id": file.get("name"),
        "name": filename,
        "kind": kind,
        "type": _mime_for(filename, kind),
        "url": file_url,
    }


def _media_kind(filename, mime):
    lower = str(filename or "").lower()
    media = str(mime or "").lower()
    if media == "image/svg+xml" or lower.endswith(".svg"):
        return ""
    if media.startswith("image/") or re.search(r"\.(png|jpe?g|gif|webp|bmp|heic|heif)$", lower):
        return "image"
    if media.startswith("video/") or re.search(r"\.(mp4|webm|mov|m4v|ogg|3gp|mkv|avi)$", lower):
        return "video"
    return ""


def _mime_for(filename, kind):
    ext = str(filename).rsplit(".", 1)[-1].lower()
    types = {
        "png": "image/png",
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
        "gif": "image/gif",
        "webp": "image/webp",
        "bmp": "image/bmp",
        "heic": "image/heic",
        "heif": "image/heif",
        "mp4": "video/mp4",
        "m4v": "video/mp4",
        "webm": "video/webm",
        "mov": "video/quicktime",
        "ogg": "video/ogg",
        "3gp": "video/3gpp",
        "mkv": "video/x-matroska",
        "avi": "video/x-msvideo",
    }
    return types.get(ext) or ("video/mp4" if kind == "video" else "image/jpeg")


def _to_html(text):
    return "".join(f"<p>{_escape_html(line) or '<br>'}</p>" for line in text.split("\n"))


def _plain(html):
    if not html:
        return ""
    text = re.sub(r"<br\s*/?>", "\n", str(html), flags=re.I)
    text = re.sub(r"</p>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    text = (
        text.replace("&nbsp;", " ")
        .replace("&amp;", "&")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&#39;", "'")
        .replace("&quot;", '"')
    )
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _escape_html(value):
    return (
        str(value)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&#39;")
    )


def _to_iso(value):
    if not value:
        value = frappe.utils.now_datetime()
    text = str(value).replace("T", " ")
    date, _, time = text.partition(" ")
    clock = (time or "00:00:00").split(".")[0]
    return f"{date}T{clock}"


def _safe_filename(name, mime):
    cleaned = re.sub(r"[^\w.-]+", "_", str(name or "attachment"))[:80]
    if re.search(r"\.[a-z0-9]+$", cleaned, flags=re.I):
        return cleaned
    extension = (mime.split("/")[1] if "/" in mime else "") or "bin"
    return f"{cleaned}.{extension}"
