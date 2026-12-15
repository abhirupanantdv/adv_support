import json
import re
from pathlib import Path

import frappe
from frappe import _
from frappe.query_builder import Criterion
from frappe.query_builder.functions import Lower
from frappe.utils.file_manager import save_file

from ticket_system.status_pass import make_status_pass, read_resolution_pass, read_status_pass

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
    "reported_by",
    "managed_by_self",
    "project",
    "resolution_decision",
    "cancellation_state",
    "information_status",
    "resolution",
]

PRIORITY_FALLBACK = ["P1(Critical)", "P2(High)", "P3(Medium)", "P4(Low)"]
TICKET_NAME = re.compile(r"^ST-\d{4}-\d+$")
FILE_NAME = re.compile(r"^[\w.-]+$")
COMMENT_NAME = re.compile(r"^[\w.-]{1,140}$")
STATUS_NOTE_PREFIXES = (
    "Ticket Created",
    "Hold (",
    "Coverage re-evaluated",
    "Service Job created:",
    "Ticket Closed",
    "Escalation rejected.",
    "Cancellation requested:",
    "Cancellation approved:",
    "Cancellation rejected.",
    "Customer approved the resolution.",
    "Customer rejected the resolution:",
    "Reopen requested on ",
    "Reopen marked valid.",
    "Reopen marked not valid.",
)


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


def _session_emails(user=None):
    user = user or frappe.session.user
    if not user or user == "Guest":
        return []
    return [email.lower() for email in _portal_emails(_account_ids(user))]


def _visible_ticket_names(limit=100):
    ticket = _doctypes()["ticket"]
    meta = frappe.get_meta(ticket)
    found = []

    def add(names):
        for name in names or []:
            if name and name not in found:
                found.append(name)

    customer = _portal_customer()
    if customer:
        add(
            frappe.get_all(
                ticket,
                filters={"customer": customer},
                pluck="name",
                order_by="modified desc",
                limit_page_length=limit,
            )
        )
    emails = _session_emails()
    if emails:
        for field in ("contact_email", "reported_by"):
            if meta.has_field(field):
                add(
                    frappe.get_all(
                        ticket,
                        filters={field: ["in", emails]},
                        pluck="name",
                        order_by="modified desc",
                        limit_page_length=limit,
                    )
                )
    return found[:limit]


def _can_use_ticket(ticket_name):
    ticket = _doctypes()["ticket"]
    meta = frappe.get_meta(ticket)
    fields = ["customer"]
    for field in ("contact_email", "reported_by"):
        if meta.has_field(field):
            fields.append(field)
    row = frappe.db.get_value(ticket, ticket_name, fields, as_dict=True)
    if not row:
        return False
    customer = _portal_customer()
    if customer and row.get("customer") == customer:
        return True
    emails = set(_session_emails())
    for field in ("contact_email", "reported_by"):
        value = str(row.get(field) or "").strip().lower()
        if value and value in emails:
            return True
    return False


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


def _requester_profile():
    user = frappe.session.user
    if not user or user == "Guest":
        return {"name": "", "email": "", "mobile": ""}
    fields = ["full_name", "email"]
    user_meta = frappe.get_meta("User")
    if user_meta.has_field("mobile_no"):
        fields.append("mobile_no")
    row = frappe.db.get_value("User", user, fields, as_dict=True) or {}
    email = _portal_user_email() or str(row.get("email") or "").strip()
    if not email and "@" in str(user):
        email = str(user).strip()
    return {
        "name": str(row.get("full_name") or "").strip(),
        "email": email,
        "mobile": str(row.get("mobile_no") or "").strip(),
    }


def _as_bool(value, default=True):
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in {"0", "false", "no", "off"}:
        return False
    if text in {"1", "true", "yes", "on"}:
        return True
    return default


def _manager_for_ticket(customer, data, profile, managed_by_self):
    from ticket_system.portal_customer import ensure_manager_account, ensure_ticket_contact

    if managed_by_self:
        email = str(profile.get("email") or "").strip()
        name = str(profile.get("name") or "").strip() or email
        mobile = str(profile.get("mobile") or "").strip()
        user = frappe.session.user
    else:
        name = str(data.get("managerName") or "").strip()
        email = str(data.get("managerEmail") or "").strip()
        mobile = str(data.get("managerMobile") or "").strip()
        if not name:
            frappe.throw(_("Add the person's name."))
        if not email:
            frappe.throw(_("Add the person's email."))
        frappe.utils.validate_email_address(email, throw=True)
        user = ensure_manager_account(name, email)
    contact = ""
    if email:
        contact = ensure_ticket_contact(customer, name, email, mobile, user=user)
    return {"contact": contact, "email": email, "mobile": mobile, "user": user}


def _assign_portal_source(payload, meta):
    if not meta.has_field("source") or payload.get("source"):
        return
    allowed = _lines(meta.get_field("source").options)
    if "Customer Portal" in allowed:
        payload["source"] = "Customer Portal"


def _email_assigned_manager(doc, profile):
    recipient = str(doc.get("contact_email") or "").strip()
    raised_email = str(profile.get("email") or "").strip()
    if "@" not in recipient or (raised_email and recipient.lower() == raised_email.lower()):
        return
    try:
        subject = str(doc.subject or doc.name).strip() or doc.name
        who = str(profile.get("name") or "").strip() or raised_email or "A portal user"
        description = frappe.utils.escape_html(_plain(doc.get("description"))).replace("\n", "<br>")
        raised = frappe.utils.escape_html(who)
        if raised_email:
            raised = f"{raised} ({frappe.utils.escape_html(raised_email)})"
        portal = frappe.utils.escape_html(frappe.utils.get_url("/ticket"))
        message = (
            f"<p>You have been asked to manage ticket {frappe.utils.escape_html(doc.name)}.</p>"
            f"<p><b>Subject:</b> {frappe.utils.escape_html(subject)}</p>"
            f"<p><b>Raised by:</b> {raised}</p>"
            f"<p><b>Description:</b></p><p>{description or 'No description was stored.'}</p>"
            f"<p>Sign in to open this ticket, reply, and add photos or videos: <a href=\"{portal}\">{portal}</a></p>"
        )
        frappe.sendmail(
            recipients=[recipient],
            subject=f"Ticket assigned to you: {subject} ({doc.name})",
            message=message,
            reference_doctype=doc.doctype,
            reference_name=doc.name,
            delayed=True,
        )
    except Exception:
        frappe.log_error(title="Assigned manager email", message=frappe.get_traceback())


def _notify_assigned_manager(doc, user):
    user = str(user or "").strip()
    if not user or user in {"Guest", "Administrator"}:
        return
    if not frappe.db.get_value("User", user, "enabled"):
        return
    from ticket_system.ticket_reply import _notify

    title = f"Ticket assigned to you: {doc.name}"
    text = _plain(doc.get("description"))[:500] or str(doc.subject or "")
    _notify(
        user,
        frappe._dict(owner=frappe.session.user, reference_doctype=doc.doctype),
        doc.name,
        title,
        text,
    )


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
        "projects": load("projects", _ticket_projects),
        "requester": _requester_profile(),
        "warnings": " ".join(str(item) for item in warnings),
    }


@frappe.whitelist(allow_guest=True, methods=["GET"])
def ticket_status(token=None):
    if isinstance(token, (list, tuple)):
        token = token[0] if token else ""
    name = read_status_pass(token)
    if not name:
        return {"ticket": None}
    return {"ticket": _public_status_card(name)}


@frappe.whitelist()
def get_tickets():
    meta = _ticket_meta()
    if not _portal_customer() and not _session_emails():
        frappe.throw(_("This account is not linked to a customer."), frappe.PermissionError)
    names = _visible_ticket_names(100)
    if not names:
        return {"tickets": []}
    fields = _present_fields(meta, TICKET_FIELDS)
    rows = frappe.get_all(
        _doctypes()["ticket"],
        fields=fields,
        filters={"name": ["in", names]},
        order_by="modified desc",
        limit_page_length=100,
    )
    names = [row.name for row in rows]
    files = _files_for(names)
    labels = _sub_category_labels([row.get("sub_category") for row in rows])
    comments = _comments_for(names)
    return {"tickets": _mapped_tickets(rows, files, labels, comments)}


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
    if meta.has_field("ticket_user_type"):
        payload["ticket_user_type"] = "Registered User"
    series = "ST-.YYYY.-.#####"
    series_field = meta.get_field("naming_series")
    if series_field:
        allowed = _lines(series_field.options)
        if not allowed or series in allowed:
            payload["naming_series"] = series

    _assign(payload, meta, "customer_site", data.get("customerSite"))
    profile = _requester_profile()
    managed_by_self = _as_bool(data.get("managedBySelf"), default=True)
    manager = _manager_for_ticket(customer, data, profile, managed_by_self)
    _assign(payload, meta, "contact_person", manager.get("contact"))
    _assign(payload, meta, "contact_email", manager.get("email"))
    _assign(payload, meta, "contact_mobile", manager.get("mobile"))
    _assign(payload, meta, "reported_by", profile.get("email"))
    if meta.has_field("managed_by_self"):
        payload["managed_by_self"] = 1 if managed_by_self else 0
    _assign_portal_source(payload, meta)
    _assign(payload, meta, "customer_equipment", data.get("customerEquipment"))
    _assign_choice(payload, meta, "ticket_type", data.get("ticketType"), "ticket type")
    category = _assign_master(payload, meta, "category", data.get("category"), "Category", "category")
    _assign_sub_category(payload, meta, category, data.get("subCategory"))
    _assign_choice(payload, meta, "impact", data.get("impact"), "impact")
    _assign_choice(payload, meta, "priority", data.get("priority"), "priority")
    _assign_project(payload, meta, data.get("project"), customer)

    description = str(data.get("description") or "").strip()
    if description and meta.has_field("description"):
        payload["description"] = _to_html(description)

    doc = frappe.get_doc(payload)
    doc.flags.from_customer_portal = True
    doc.insert()
    if not managed_by_self:
        _email_assigned_manager(doc, profile)
        _notify_assigned_manager(doc, manager.get("user"))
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
    if not _can_use_ticket(ticket):
        frappe.throw(_("You cannot update this ticket."), frappe.PermissionError)
    images = _reply_images(ticket_doctype, ticket, data.get("images"))
    body, embedded_id, embedded_snippet = _peel_reply_line(text)
    if not body and not images:
        frappe.throw(_("Write a reply."))
    reply_to = _reply_target(ticket_doctype, ticket, data.get("replyTo")) or _reply_target(
        ticket_doctype, ticket, embedded_id
    )
    snippet, author = embedded_snippet, ""
    if reply_to:
        looked_up, looked_author = _comment_snippet(reply_to)
        snippet = snippet or looked_up
        author = looked_author

    user = frappe.session.user
    full_name = frappe.db.get_value("User", user, "full_name") or user
    frappe.get_doc(
        {
            "doctype": "Comment",
            "comment_type": "Comment",
            "reference_doctype": ticket_doctype,
            "reference_name": ticket,
            "comment_email": user,
            "comment_by": full_name,
            "content": _reply_html(body, images, reply_to, snippet, author),
        }
    ).insert(ignore_permissions=True)

    doc = frappe.get_doc(ticket_doctype, ticket)
    if doc.status == "Resolved":
        doc.request_reopen(text or "Customer replied on the portal.", ignore_permissions=True)
        doc.reload()
    labels = _sub_category_labels([doc.get("sub_category")])
    files = _files_for([doc.name])
    comments = _comments_for([doc.name])
    return {"ticket": _mapped_tickets([doc.as_dict()], files, labels, comments)[0]}


@frappe.whitelist(methods=["POST"])
def portal_resolution_decision():
    data = _request_data()
    doc = _portal_ticket(data.get("ticket"))
    doc.flags.portal_gate = True
    doc.decide_resolution(data.get("decision"), data.get("reason"))
    doc.reload()
    return {"ticket": _one_ticket(doc)}


@frappe.whitelist(methods=["POST"])
def portal_request_cancellation():
    data = _request_data()
    doc = _portal_ticket(data.get("ticket"))
    doc.flags.portal_gate = True
    doc.request_cancellation(data.get("reason"))
    doc.reload()
    return {"ticket": _one_ticket(doc)}


@frappe.whitelist(allow_guest=True)
def resolution_link(token=None):
    name = read_resolution_pass(token or (_request_data().get("token")))
    if not name or not frappe.db.exists("Service Ticket", name):
        return {"ticket": None}
    row = frappe.db.get_value(
        "Service Ticket",
        name,
        ["name", "subject", "status", "resolution", "resolution_decision"],
        as_dict=True,
    )
    return {
        "ticket": {
            "id": row.name,
            "subject": row.subject or "",
            "status": row.status or "",
            "resolution": _plain(row.resolution),
            "resolutionDecision": row.resolution_decision or "",
        }
    }


@frappe.whitelist(allow_guest=True, methods=["POST"])
def submit_resolution_decision():
    data = _request_data()
    name = read_resolution_pass(data.get("token"))
    if not name:
        frappe.throw(_("This link is not valid."))
    doc = frappe.get_doc("Service Ticket", name)
    doc.flags.portal_gate = True
    doc.decide_resolution(data.get("decision"), data.get("reason"))
    return {"status": doc.status, "resolutionDecision": doc.resolution_decision}


def _portal_ticket(name):
    name = str(name or "").strip()
    if not TICKET_NAME.match(name) or not frappe.db.exists("Service Ticket", name):
        frappe.throw(_("Ticket not found"), frappe.DoesNotExistError)
    if not _can_use_ticket(name):
        frappe.throw(_("You cannot update this ticket."), frappe.PermissionError)
    return frappe.get_doc("Service Ticket", name)


def _one_ticket(doc):
    labels = _sub_category_labels([doc.get("sub_category")])
    files = _files_for([doc.name])
    comments = _comments_for([doc.name])
    return _mapped_tickets([doc.as_dict()], files, labels, comments)[0]


@frappe.whitelist()
def get_notifications():
    user = frappe.session.user
    if not user or user == "Guest":
        frappe.throw(_("Sign in to continue."), frappe.PermissionError)
    ticket = _doctypes()["ticket"]
    filters = {"for_user": user, "document_type": ticket, "read": 0}
    names = _visible_ticket_names(500)
    if not names:
        return {"unread": 0, "notifications": []}
    filters["document_name"] = ["in", names]
    rows = frappe.get_all(
        "Notification Log",
        filters=filters,
        fields=["name", "title", "description", "document_name", "read", "creation"],
        order_by="modified desc",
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
    if not _can_use_ticket(ticket) and not frappe.has_permission(ticket_doctype, "write", doc=ticket):
        frappe.throw(_("You cannot update this ticket."), frappe.PermissionError)

    uploaded = frappe.request.files.get("file") if frappe.request else None
    if not uploaded:
        frappe.throw(_("Add a file."))
    filename = uploaded.filename or "attachment"
    mime = (uploaded.content_type or "").split(";")[0].strip()
    content = uploaded.read()
    if _upload_blocked(filename, mime):
        frappe.throw(_("This file type cannot be added."))
    kind = _media_kind(filename, mime) or "file"
    if not content:
        frappe.throw(_("The file is empty."))
    limit = 10 * 1024 * 1024 if kind == "image" else 25 * 1024 * 1024
    if len(content) > limit:
        frappe.throw(_("Each photo must be under 10 MB.") if kind == "image" else _("Each file must be under 25 MB."))

    fallback = "video/mp4" if kind == "video" else "image/jpeg" if kind == "image" else (mime or "application/octet-stream")
    safe_name = _safe_filename(filename, fallback)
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


def _ticket_projects():
    customer = _portal_customer()
    user = frappe.session.user
    if not customer or not user or user == "Guest" or not frappe.db.exists("DocType", "Project"):
        return []
    rows = frappe.db.sql(
        """select p.name, p.project_name
        from `tabProject` p
        inner join `tabProject User` pu
            on pu.parent = p.name
            and pu.parenttype = 'Project'
            and pu.user = %s
        where ifnull(p.status, 'Open') not in ('Completed', 'Cancelled')
            and (ifnull(p.customer, '') = '' or p.customer = %s)
        order by p.project_name asc
        limit 200""",
        (user, customer),
        as_dict=True,
    )
    return [{"name": row.name, "label": row.project_name or row.name} for row in rows]


def _assign_project(payload, meta, value, customer):
    text = str(value or "").strip()
    if not text or not meta.has_field("project"):
        return
    if not frappe.db.exists("Project", text):
        frappe.throw(_("Choose a project from the list."))
    owner = str(frappe.db.get_value("Project", text, "customer") or "").strip()
    if owner and owner != customer:
        frappe.throw(_("Choose a project for your account."))
    if not frappe.db.exists(
        "Project User",
        {"parent": text, "parenttype": "Project", "user": frappe.session.user},
    ):
        frappe.throw(_("Choose a project you belong to."))
    payload["project"] = text


def _project_label(name):
    name = str(name or "").strip()
    if not name or not frappe.db.exists("DocType", "Project"):
        return name
    return frappe.db.get_value("Project", name, "project_name") or name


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
            fields=["name", "file_name", "file_url", "attached_to_name", "owner", "file_size", "creation"],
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


def _mapped_tickets(rows, files, sub_labels, comments):
    contact_labels = _contact_labels([row.get("contact_person") for row in rows])
    reporter_names = _reporter_names([row.get("reported_by") for row in rows])
    return [
        _map_ticket(
            row,
            files.get(row.name, []),
            sub_labels,
            comments.get(row.name, []),
            contact_labels,
            reporter_names,
        )
        for row in rows
    ]


def _contact_labels(names):
    wanted = []
    for name in names:
        text = str(name or "").strip()
        if text and text not in wanted:
            wanted.append(text)
    if not wanted or not frappe.db.exists("DocType", "Contact"):
        return {}
    rows = frappe.get_all(
        "Contact",
        filters={"name": ["in", wanted]},
        fields=["name", "full_name"],
        limit_page_length=len(wanted),
    )
    return {row.name: (row.full_name or "").strip() or row.name for row in rows}


def _reporter_names(emails):
    wanted = []
    for email in emails:
        text = str(email or "").strip().lower()
        if "@" in text and text not in wanted:
            wanted.append(text)
    if not wanted or not frappe.db.exists("DocType", "User"):
        return {}
    found = {}
    rows = frappe.get_all(
        "User",
        filters={"name": ["in", wanted]},
        fields=["name", "full_name"],
        limit_page_length=len(wanted),
    )
    for row in rows:
        found[str(row.name).lower()] = (row.full_name or "").strip()
    missing = [email for email in wanted if email not in found]
    if missing and frappe.get_meta("User").has_field("email"):
        rows = frappe.get_all(
            "User",
            filters={"email": ["in", missing]},
            fields=["email", "full_name"],
            limit_page_length=len(missing),
        )
        for row in rows:
            found[str(row.email).lower()] = (row.full_name or "").strip()
    return found


def _map_ticket(doc, files, sub_labels=None, comments=None, contact_labels=None, reporter_names=None):
    description = _plain(doc.get("description"))
    created = _to_iso(doc.get("reported_datetime") or doc.get("creation"))
    updated = _to_iso(doc.get("modified") or doc.get("reported_datetime") or doc.get("creation"))
    subject = doc.get("subject") or doc.get("name")
    sub_name = doc.get("sub_category") or ""
    sub_labels = sub_labels or {}
    if contact_labels is None:
        contact_labels = _contact_labels([doc.get("contact_person")])
    if reporter_names is None:
        reporter_names = _reporter_names([doc.get("reported_by")])
    contact_id = doc.get("contact_person") or ""
    reported = str(doc.get("reported_by") or "").strip()
    return {
        "id": doc.get("name"),
        "subject": subject,
        "customer": doc.get("customer") or "",
        "customerSite": doc.get("customer_site") or "",
        "contactPerson": contact_id,
        "managerName": contact_labels.get(contact_id) or "",
        "contactEmail": doc.get("contact_email") or "",
        "contactMobile": doc.get("contact_mobile") or "",
        "reportedBy": reported,
        "reportedByName": reporter_names.get(reported.lower()) or "",
        "managedBySelf": _as_bool(doc.get("managed_by_self"), default=True),
        "customerEquipment": doc.get("customer_equipment") or "",
        "ticketType": doc.get("ticket_type") or "",
        "category": doc.get("category") or "",
        "project": _project_label(doc.get("project")),
        "subCategory": sub_name,
        "subCategoryLabel": sub_labels.get(sub_name) or sub_name,
        "impact": doc.get("impact") or "",
        "priority": doc.get("priority") or "",
        "status": doc.get("status") or "",
        "erpStatus": doc.get("status") or "",
        "resolutionDecision": doc.get("resolution_decision") or "",
        "cancellationState": doc.get("cancellation_state") or "",
        "informationStatus": doc.get("information_status") or "",
        "description": description,
        "createdAt": created,
        "updatedAt": updated,
        "statusPass": make_status_pass(doc.get("name")),
        "attachments": _ticket_attachments(files),
        "messages": _thread_messages(comments),
    }


PUBLIC_STATUS_FIELDS = [
    "name",
    "subject",
    "customer",
    "customer_site",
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


def _public_status_card(name):
    doctypes = _doctypes()
    ticket = doctypes["ticket"]
    if not frappe.db.exists("DocType", ticket) or not frappe.db.exists(ticket, name):
        return None
    meta = frappe.get_meta(ticket)
    fields = _present_fields(meta, PUBLIC_STATUS_FIELDS)
    row = frappe.db.get_value(ticket, name, fields, as_dict=True)
    if not row:
        return None
    sub_name = row.get("sub_category") or ""
    labels = _sub_category_labels([sub_name])
    description = _plain(row.get("description"))
    if len(description) > 1500:
        description = description[:1499].rstrip() + "…"
    return {
        "id": row.get("name") or name,
        "subject": row.get("subject") or name,
        "status": row.get("status") or "",
        "ticketType": row.get("ticket_type") or "",
        "category": row.get("category") or "",
        "subCategory": labels.get(sub_name) or sub_name,
        "priority": row.get("priority") or "",
        "impact": row.get("impact") or "",
        "customer": row.get("customer") or "",
        "customerSite": row.get("customer_site") or "",
        "equipment": row.get("customer_equipment") or "",
        "description": description,
        "createdAt": _to_iso(row.get("reported_datetime") or row.get("creation")),
        "updatedAt": _to_iso(row.get("modified") or row.get("reported_datetime") or row.get("creation")),
    }


def _thread_messages(comments):
    portal_user = str(frappe.session.user or "").strip().lower()
    pending = []
    images = []
    for comment in comments or []:
        if not str(comment.get("comment_by") or "").strip():
            continue
        text, comment_images, reply_id, reply_text, reply_author = _split_comment(comment.get("content"))
        if not text and not comment_images:
            continue
        owner = str(comment.get("owner") or "").strip().lower()
        email = str(comment.get("comment_email") or "").strip().lower()
        mine = bool(portal_user) and (owner == portal_user or email == portal_user)
        pending.append((comment, text, comment_images, mine, reply_id, reply_text, reply_author))
        images.extend(comment_images)
    by_url = _image_files(images)
    messages = []
    for comment, text, comment_images, mine, reply_id, reply_text, reply_author in pending:
        kind = "alert" if _is_status_note(text) and not comment_images else "message"
        messages.append(
            {
                "id": comment.get("name"),
                "from": "you" if mine else "support",
                "author": "" if mine else str(comment.get("comment_by") or "").strip(),
                "text": text,
                "images": [_image_payload(image, by_url) for image in comment_images],
                "at": _to_iso(comment.get("creation")),
                "kind": kind,
                "replyTo": reply_id,
                "replyText": reply_text,
                "replyAuthor": reply_author,
            }
        )
    by_id = {message["id"]: message for message in messages}
    for message in messages:
        target_id = message.pop("replyTo", "") or ""
        saved_text = message.pop("replyText", "") or ""
        saved_author = message.pop("replyAuthor", "") or ""
        target = by_id.get(target_id)
        if target or target_id or saved_text:
            snippet = ""
            if target:
                snippet = str(target.get("text") or "").strip()
                if not snippet and target.get("images"):
                    snippet = "Attachment"
            snippet = (snippet or saved_text or "Message")[:180]
            if target and target.get("from") == "you":
                author = "You"
            elif target:
                author = str(target.get("author") or "").strip() or saved_author or "Service management"
            else:
                author = saved_author
            message["replyTo"] = {"id": target_id, "text": snippet, "author": author}
        else:
            message["replyTo"] = None
    return messages


def _ticket_attachments(files):
    return [item for item in (_map_file(file) for file in files or []) if item]


def _reply_images(ticket_doctype, ticket, raw):
    items = raw or []
    if isinstance(items, str):
        items = [part.strip() for part in items.split(",") if part.strip()]
    if not isinstance(items, (list, tuple)):
        frappe.throw(_("Add a file."))
    if len(items) > 4:
        frappe.throw(_("You can add up to 4 files."))
    saved = []
    seen = set()
    user = frappe.session.user
    for item in items:
        name = str(item or "").strip()
        if not name or name in seen or not FILE_NAME.match(name):
            frappe.throw(_("Add a file."))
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
            or _upload_blocked(row.file_name, "")
        ):
            frappe.throw(_("Add a file."))
        url = str(row.file_url or "")
        if not _local_file_url(url):
            frappe.throw(_("Add a file."))
        saved.append(row)
    return saved


def _reply_target(ticket_doctype, ticket, raw):
    name = str(raw or "").strip()
    if not name or not COMMENT_NAME.match(name) or not frappe.db.exists("Comment", name):
        return ""
    row = frappe.db.get_value(
        "Comment",
        name,
        ["reference_doctype", "reference_name", "comment_type"],
        as_dict=True,
    )
    if (
        not row
        or row.reference_doctype != ticket_doctype
        or row.reference_name != ticket
        or row.comment_type != "Comment"
    ):
        return ""
    return name


def _is_status_note(text):
    value = str(text or "").strip()
    return any(value == prefix or value.startswith(prefix) for prefix in STATUS_NOTE_PREFIXES)


def _comment_snippet(name):
    row = frappe.db.get_value(
        "Comment",
        name,
        ["content", "comment_by", "owner", "comment_email"],
        as_dict=True,
    )
    if not row:
        return "Message", ""
    text, comment_images, _reply_id, reply_text, _reply_author = _split_comment(row.content)
    snippet = (text or reply_text or "").strip()
    if not snippet and comment_images:
        snippet = "Attachment"
    portal_user = str(frappe.session.user or "").strip().lower()
    owner = str(row.owner or "").strip().lower()
    email = str(row.comment_email or "").strip().lower()
    mine = bool(portal_user) and (owner == portal_user or email == portal_user)
    author = "You" if mine else (str(row.comment_by or "").strip() or "Service management")
    return (snippet or "Message")[:180], author


def _peel_reply_line(text):
    match = _REPLY_LINE.match(str(text or ""))
    if not match:
        return str(text or "").strip(), "", ""
    rest = str(text or "")[match.end() :].strip()
    return rest, match.group(1), match.group(2).strip()


def _reply_html(text, images, reply_to="", snippet="", author=""):
    parts = []
    if reply_to:
        quote = _escape_html((snippet or "Message")[:180])
        who = _escape_html(author or "")
        parts.append(f'<blockquote data-reply-to="{_escape_html(reply_to)}" data-reply-author="{who}"><p>{quote}</p></blockquote>')
    if text:
        parts.append(_to_html(text))
    for row in images:
        kind = _media_kind(row.file_name, "") or "file"
        url = _escape_html(row.file_url)
        name = _escape_html(row.file_name or "File")
        if kind == "image":
            parts.append(f'<p><img src="{url}" alt="{name}"></p>')
        elif kind == "video":
            parts.append(f'<p><video src="{url}"></video></p>')
        else:
            parts.append(f'<p><a href="{url}" data-kind="file">{name}</a></p>')
    return "".join(parts)


_MEDIA_TAG = re.compile(r"<(img|video)\b[^>]*>", re.I)
_FILE_LINK = re.compile(r"""<a\b(?=[^>]*\bdata-kind\s*=\s*(?:"file"|'file'))[^>]*>.*?</a>""", re.I | re.S)
_IMG_ATTR = re.compile(r"""\b(src|alt|href)\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.I)
_REPLY_MARK = re.compile(
    r"""<span\b[^>]*\bdata-reply-to\s*=\s*(?:"([^"]*)"|'([^']*)')[^>]*>(?:\s*</span>)?""",
    re.I,
)
_REPLY_QUOTE = re.compile(r"<blockquote\b([^>]*)>(.*?)</blockquote>", re.I | re.S)
_REPLY_ATTR = re.compile(
    r"""\b(data-reply-to|data-reply-author)\s*=\s*(?:"([^"]*)"|'([^']*)')""",
    re.I,
)
_REPLY_LINE = re.compile(r"^> \[([\w.-]{1,140})\] ([^\n]*)(?:\n|$)")


def _tag_attrs(tag):
    attrs = {}
    for attr in _IMG_ATTR.finditer(tag):
        attrs[attr.group(1).lower()] = attr.group(2) if attr.group(2) is not None else attr.group(3)
    return attrs


def _quote_attrs(attrs):
    found = {}
    for match in _REPLY_ATTR.finditer(attrs or ""):
        found[match.group(1).lower()] = _unescape_html(
            match.group(2) if match.group(2) is not None else match.group(3) or ""
        ).strip()
    return found


def _split_comment(html):
    raw = str(html or "")
    reply_to = ""
    reply_text = ""
    reply_author = ""
    quote = _REPLY_QUOTE.search(raw)
    if quote:
        attrs = _quote_attrs(quote.group(1))
        if attrs.get("data-reply-to"):
            reply_to = attrs.get("data-reply-to") or ""
            reply_author = attrs.get("data-reply-author") or ""
            reply_text = _plain(quote.group(2))
            raw = raw[: quote.start()] + raw[quote.end() :]
    mark = _REPLY_MARK.search(raw)
    if mark:
        reply_to = reply_to or _unescape_html(mark.group(1) if mark.group(1) is not None else mark.group(2) or "").strip()
        raw = raw[: mark.start()] + raw[mark.end() :]
    images = []

    def repl(match):
        kind = "video" if match.group(1).lower() == "video" else "image"
        attrs = _tag_attrs(match.group(0))
        url = _local_file_url(attrs.get("src") or "")
        if not url:
            return match.group(0)
        name = _unescape_html(attrs.get("alt") or "").strip() or ("Video" if kind == "video" else "Photo")
        images.append({"url": url, "name": name, "kind": kind})
        return ""

    def file_repl(match):
        tag = match.group(0)
        attrs = _tag_attrs(tag)
        url = _local_file_url(attrs.get("href") or "")
        if not url:
            return tag
        name = _plain(re.sub(r"^<a\b[^>]*>|</a>$", "", tag, flags=re.I)) or "File"
        images.append({"url": url, "name": name, "kind": "file"})
        return ""

    without = _MEDIA_TAG.sub(repl, raw)
    without = _FILE_LINK.sub(file_repl, without)
    text, peeled_id, peeled_text = _peel_reply_line(_plain(without))
    if peeled_id:
        reply_to = reply_to or peeled_id
        reply_text = reply_text or peeled_text
    return text, images, reply_to, reply_text, reply_author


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
    file_url = file.get("file_url") or ""
    if not file.get("name") or not str(file_url).startswith("/"):
        return None
    kind = _media_kind(filename, "") or "file"
    owner = str(file.get("owner") or "").strip().lower()
    portal_user = str(frappe.session.user or "").strip().lower()
    created = file.get("creation")
    try:
        size = int(file.get("file_size") or 0)
    except (TypeError, ValueError):
        size = 0
    return {
        "id": file.get("name"),
        "name": filename,
        "kind": kind,
        "type": _mime_for(filename, kind),
        "url": file_url,
        "source": "you" if portal_user and owner == portal_user else "desk",
        "size": size,
        "createdAt": _to_iso(created) if created else "",
    }


def _upload_blocked(filename, mime):
    lower = str(filename or "").lower()
    media = str(mime or "").lower()
    return media == "image/svg+xml" or lower.endswith(".svg")


def _media_kind(filename, mime):
    lower = str(filename or "").lower()
    media = str(mime or "").lower()
    if _upload_blocked(filename, mime):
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
        "pdf": "application/pdf",
        "txt": "text/plain",
        "csv": "text/csv",
        "doc": "application/msword",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "xls": "application/vnd.ms-excel",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "ppt": "application/vnd.ms-powerpoint",
        "pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "zip": "application/zip",
    }
    found = types.get(ext)
    if found:
        return found
    if kind == "video":
        return "video/mp4"
    if kind == "image":
        return "image/jpeg"
    return "application/octet-stream"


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
