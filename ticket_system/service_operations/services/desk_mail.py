"""Official AnantDV Service Desk letters for customers."""

from __future__ import annotations

import frappe

NAVY = "#0B1F33"
INK = "#1C2833"
MUTED = "#5C6B7A"
RULE = "#D5DDE5"
PAPER = "#F4F7F8"

RECEIVED_SUBJECT = "Service Support: Ticket {{ doc.name }} received"
CREATED_SUBJECT = "Service Support: Ticket {{ doc.name }} opened"
STATUS_SUBJECT = "AnantDV Service Desk: Ticket {{ doc.name }} is {{ 'Opened' if doc.status == 'Open' else doc.status }}"
RESOLUTION_SUBJECT = "AnantDV Service Desk: Please confirm ticket {{ doc.name }}"
DETAILS_SUBJECT = "AnantDV Service Desk: Details required for ticket {{ doc.name }}"

_ROWS = (
	("Ticket number", "{{ doc.name }}"),
	("Status", "{{ 'Opened' if doc.status == 'Open' else (doc.status or 'Not recorded') }}"),
	("Subject", "{{ doc.subject or 'Not recorded' }}"),
	("Reported", "{{ doc.reported_datetime or 'Not recorded' }}"),
	("Priority", "{{ doc.priority or 'Not recorded' }}"),
	("Impact", "{{ doc.impact or 'Not recorded' }}"),
	("Type", "{{ doc.ticket_type or 'Not recorded' }}"),
	("Category", "{{ doc.category or 'Not recorded' }}"),
	("Sub-category", "{{ doc.sub_category or 'Not recorded' }}"),
	("Customer", "{{ doc.customer_name or doc.customer or 'Not recorded' }}"),
	("Site", "{{ doc.customer_site or 'Not recorded' }}"),
	("Contact email", "{{ doc.contact_email or 'Not recorded' }}"),
	("Telephone", "{{ doc.contact_mobile or 'Not recorded' }}"),
	("Equipment", "{{ doc.item_name or doc.customer_equipment or 'Not recorded' }}"),
	("Serial number", "{{ doc.serial_no or 'Not recorded' }}"),
	("Assigned technician", "{{ doc.assigned_technician or 'Not yet assigned' }}"),
	("How it was raised", "{{ doc.source or 'Not recorded' }}"),
)


def _rows(rows=_ROWS) -> str:
	cells = []
	for label, value in rows:
		cells.append(
			"<tr>"
			f'<td style="width:168px;padding:10px 12px;border-bottom:1px solid {RULE};'
			f'color:{MUTED};font-size:13px;vertical-align:top;">{label}</td>'
			f'<td style="padding:10px 12px;border-bottom:1px solid {RULE};'
			f'color:{INK};font-size:14px;vertical-align:top;">{value}</td>'
			"</tr>"
		)
	return "".join(cells)


_OPEN_ROWS = tuple(("Status", "Opened") if label == "Status" else (label, value) for label, value in _ROWS)
_RECEIVED_ROWS = tuple(("Status", "Received") if label == "Status" else (label, value) for label, value in _ROWS)


def letter(opening: str, closing: str, extra: str = "") -> str:
	"""A complete HTML letter. Placeholders stay as Jinja until the message is rendered."""
	return f"""\
<div style="margin:0;padding:24px 12px;background:{PAPER};font-family:Georgia,'Times New Roman',serif;color:{INK};">
  <table role="presentation" cellpadding="0" cellspacing="0" width="100%" style="max-width:640px;margin:0 auto;background:#ffffff;border:1px solid {RULE};">
    <tr>
      <td style="background:{NAVY};padding:22px 28px;">
        <div style="font-family:Arial,Helvetica,sans-serif;font-size:12px;letter-spacing:0.18em;color:#D5DDE5;">ANANTDV</div>
        <div style="font-family:Arial,Helvetica,sans-serif;font-size:22px;line-height:1.3;color:#ffffff;font-weight:bold;margin-top:4px;">Service Desk</div>
      </td>
      <td style="background:{NAVY};padding:22px 28px;text-align:right;font-family:Arial,Helvetica,sans-serif;font-size:12px;line-height:1.5;color:#D5DDE5;">
        Help desk correspondence<br>{{{{ doc.name }}}}
      </td>
    </tr>
    <tr>
      <td colspan="2" style="padding:28px 28px 8px;font-size:16px;line-height:1.6;">
        <p style="margin:0 0 16px;">Dear {{{{ doc.customer_name or "Customer" }}}},</p>
        <p style="margin:0 0 16px;">{opening}</p>
      </td>
    </tr>
    <tr>
      <td colspan="2" style="padding:0 28px 8px;">
        <p style="margin:0 0 8px;font-family:Arial,Helvetica,sans-serif;font-size:12px;letter-spacing:0.08em;color:{MUTED};">TICKET RECORD</p>
        <table role="presentation" cellpadding="0" cellspacing="0" width="100%" style="border-top:1px solid {RULE};border-left:1px solid {RULE};border-right:1px solid {RULE};">
          {_rows()}
        </table>
      </td>
    </tr>
    <tr>
      <td colspan="2" style="padding:20px 28px 8px;">
        <p style="margin:0 0 8px;font-family:Arial,Helvetica,sans-serif;font-size:12px;letter-spacing:0.08em;color:{MUTED};">DESCRIPTION</p>
        <div style="padding:12px 14px;border:1px solid {RULE};font-size:14px;line-height:1.6;">{{{{ (doc.description or "No description was provided.") | safe }}}}</div>
        {extra}
      </td>
    </tr>
    <tr>
      <td colspan="2" style="padding:8px 28px 28px;font-size:16px;line-height:1.6;">
        <p style="margin:0 0 16px;">{closing}</p>
        <p style="margin:0;">Yours faithfully,<br><strong>AnantDV Service Desk</strong></p>
      </td>
    </tr>
    <tr>
      <td colspan="2" style="padding:14px 28px;background:{PAPER};border-top:1px solid {RULE};font-family:Arial,Helvetica,sans-serif;font-size:11px;line-height:1.5;color:{MUTED};">
        AnantDV Service Desk. This is an official notice about the ticket named above. A reply to this message is filed on that same ticket.
      </td>
    </tr>
  </table>
</div>
"""


def service_support_message(heading: str, lead: str, rows, closing: str) -> str:
	"""The Service Support notice shown to the customer. Official wording, with the full record."""
	return f"""\
<div style="font-family:Arial,Helvetica,sans-serif;max-width:650px;margin:0 auto;background:#f4f6f8;padding:24px;color:{INK};">
  <div style="background:{NAVY};padding:28px 24px;text-align:center;">
    <h1 style="margin:0;color:#ffffff;font-size:28px;font-weight:bold;letter-spacing:0.02em;">Service Support</h1>
    <p style="margin:8px 0 0;color:#d5dde5;font-size:13px;">AnantDV Service Desk</p>
  </div>
  <div style="background:#ffffff;padding:28px 24px;border:1px solid {RULE};border-top:0;">
    <h2 style="margin:0 0 16px;color:{NAVY};font-size:22px;">{heading}</h2>
    <p style="margin:0 0 12px;">Dear {{{{ doc.customer_name or "Customer" }}}},</p>
    <p style="margin:0 0 20px;line-height:1.6;">{lead}</p>
    <div style="background:#f4f7fb;border-left:4px solid {NAVY};padding:16px 18px;margin:0 0 24px;">
      <p style="margin:0;color:{MUTED};font-size:12px;letter-spacing:0.08em;">SERVICE TICKET NUMBER</p>
      <h2 style="margin:6px 0 0;color:{NAVY};font-size:26px;">{{{{ doc.name }}}}</h2>
    </div>
    <h3 style="margin:0 0 8px;color:{INK};font-size:16px;">Ticket information</h3>
    <table role="presentation" cellpadding="0" cellspacing="0" width="100%" style="border-top:1px solid {RULE};border-left:1px solid {RULE};border-right:1px solid {RULE};">
      {_rows(rows)}
    </table>
    <h3 style="margin:24px 0 8px;color:{INK};font-size:16px;">Description</h3>
    <div style="padding:12px 14px;border:1px solid {RULE};line-height:1.6;font-size:14px;">{{{{ (doc.description or "No description was provided.") | safe }}}}</div>
    <p style="margin:20px 0 0;line-height:1.6;">{closing}</p>
    <p style="margin:20px 0 0;">Yours faithfully,<br><strong style="color:{NAVY};">Service Support Team</strong><br>AnantDV Service Desk</p>
  </div>
  <div style="text-align:center;padding:14px;color:{MUTED};font-size:12px;">Official notice from the AnantDV Service Desk.</div>
</div>
"""


_RECORD = (
	"This notice is the official record of that ticket. "
	"Please quote the ticket number in any further correspondence."
)
RECEIVED_MESSAGE = service_support_message(
	"Service request received",
	"Your service request has been received by the AnantDV Service Desk. " + _RECORD,
	_RECEIVED_ROWS,
	"The Service Desk will write to you when the ticket is opened. A reply to this message is filed on the same ticket.",
)
CREATED_MESSAGE = service_support_message(
	"Service request opened",
	"Your service request has been opened with the AnantDV Service Desk. " + _RECORD,
	_OPEN_ROWS,
	"The Service Desk will review the request and write to you when the status changes. A reply to this message is filed on the same ticket.",
)

STATUS_MESSAGE = letter(
	"The AnantDV Service Desk has updated your request. The status is now <strong>{{ 'Opened' if doc.status == 'Open' else (doc.status or 'Not recorded') }}</strong>. "
	"The record below is the official copy of the ticket as it stands.",
	"We will write again when there is a further change.",
	extra=(
		"{% if doc.resolution %}"
		f'<p style="margin:20px 0 8px;font-family:Arial,Helvetica,sans-serif;font-size:12px;letter-spacing:0.08em;color:{MUTED};">RESOLUTION</p>'
		'<div style="padding:12px 14px;border:1px solid ' + RULE + ';font-size:14px;line-height:1.6;">{{ doc.resolution | safe }}</div>'
		"{% endif %}"
	),
)

RESOLUTION_MESSAGE = letter(
	"The AnantDV Service Desk has marked ticket <strong>{{ doc.name }}</strong> resolved. "
	"Close the ticket if the matter is solved. Reopen it if it is not. "
	"Closing records your acceptance. Reopening sends this same ticket back to the service desk.",
	"Choose one of the actions below. A reply to this email also reopens the ticket.",
	extra=(
		f'<p style="margin:20px 0 8px;font-family:Arial,Helvetica,sans-serif;font-size:12px;letter-spacing:0.08em;color:{MUTED};">RESOLUTION</p>'
		'<div style="padding:12px 14px;border:1px solid ' + RULE + ';font-size:14px;line-height:1.6;">{{ (doc.resolution or "No resolution text was recorded.") | safe }}</div>'
		'<p style="margin:16px 0 0;">'
		f'<a href="{{{{ review_url }}}}" style="display:inline-block;margin:0 12px 8px 0;padding:10px 16px;background:{NAVY};color:#ffffff;text-decoration:none;font-family:Arial,Helvetica,sans-serif;font-size:14px;">Close the ticket</a>'
		f'<a href="{{{{ review_url }}}}" style="display:inline-block;margin:0 0 8px 0;padding:10px 16px;background:#ffffff;color:{NAVY};text-decoration:none;border:1px solid {NAVY};font-family:Arial,Helvetica,sans-serif;font-size:14px;">Reopen the ticket</a>'
		"</p>"
	),
)

DETAILS_MESSAGE = letter(
	"The AnantDV Service Desk cannot continue this request until the missing customer details are supplied. "
	"Please reply to this email with the customer name, a contact person, and a telephone number.",
	"Work on the ticket stays on hold until those details are received.",
)

_DESK_ROWS = (
	("Ticket number", "{{ doc.name }}"),
	("Subject", "{{ doc.subject or 'Not recorded' }}"),
	("Status", "{{ doc.status or 'Not recorded' }}"),
	("Priority", "{{ doc.priority or 'Not recorded' }}"),
	("Impact", "{{ doc.impact or 'Not recorded' }}"),
	("Urgency", "{{ doc.urgency or 'Not recorded' }}"),
	("Type", "{{ doc.ticket_type or 'Not recorded' }}"),
	("Category", "{{ doc.incident_category or doc.service_category or 'Not recorded' }}"),
	("Sub-category", "{{ doc.incident_subcategory or 'Not recorded' }}"),
	("Request type", "{{ doc.service_request_type or 'Not recorded' }}"),
	("Customer", "{{ doc.customer_name or doc.customer or 'Not recorded' }}"),
	("Site", "{{ doc.customer_site or 'Not recorded' }}"),
	("Contact person", "{{ doc.contact_person or 'Not recorded' }}"),
	("Contact email", "{{ doc.contact_email or 'Not recorded' }}"),
	("Telephone", "{{ doc.contact_mobile or 'Not recorded' }}"),
	("Equipment", "{{ doc.item_name or doc.customer_equipment or 'Not recorded' }}"),
	("Serial number", "{{ doc.serial_no or 'Not recorded' }}"),
	("Assignment group", "{{ doc.assignment_group or 'Not assigned' }}"),
	("Assigned owner", "{{ doc.assigned_to or 'Unassigned' }}"),
	("Assigned technician", "{{ doc.assigned_technician or 'Not yet assigned' }}"),
	("Reported", "{{ frappe.utils.format_datetime(doc.reported_datetime) if doc.reported_datetime else 'Not recorded' }}"),
	("How it was raised", "{{ doc.source or 'Not recorded' }}"),
	("Response due", "{{ frappe.utils.format_datetime(doc.response_due) if doc.response_due else 'Not set' }}"),
	("Resolution due", "{{ frappe.utils.format_datetime(doc.resolution_due) if doc.resolution_due else 'Not set' }}"),
)


def helpdesk_notice(heading: str, lead: str, action: str | None = None) -> str:
	"""Internal help-desk letter. Heading and lead are already safe to place in HTML."""
	cells = []
	for label, value in _DESK_ROWS:
		cells.append(
			"<tr>"
			f'<td style="width:168px;padding:10px 12px;border-bottom:1px solid {RULE};'
			f'color:{MUTED};font-family:Arial,Helvetica,sans-serif;font-size:13px;vertical-align:top;">{label}</td>'
			f'<td style="padding:10px 12px;border-bottom:1px solid {RULE};'
			f'color:{INK};font-family:Arial,Helvetica,sans-serif;font-size:14px;vertical-align:top;">{value}</td>'
			"</tr>"
		)
	rows = "".join(cells)
	action_text = action or (
		"Open the ticket and review the customer, equipment, and due dates above. "
		"If the ticket is still unassigned, the member who will carry the work should accept ownership on the ticket. "
		"Record all progress on the ticket. Do not write to the customer from a personal mailbox."
	)
	return f"""\
<div style="margin:0;padding:24px 12px;background:{PAPER};font-family:Georgia,'Times New Roman',serif;color:{INK};">
  <table role="presentation" cellpadding="0" cellspacing="0" width="100%" style="max-width:640px;margin:0 auto;background:#ffffff;border:1px solid {RULE};">
    <tr>
      <td style="background:{NAVY};padding:22px 28px;">
        <div style="font-family:Arial,Helvetica,sans-serif;font-size:12px;letter-spacing:0.18em;color:#D5DDE5;">ANANTDV</div>
        <div style="font-family:Arial,Helvetica,sans-serif;font-size:22px;line-height:1.3;color:#ffffff;font-weight:bold;margin-top:4px;">Help Desk</div>
      </td>
      <td style="background:{NAVY};padding:22px 28px;text-align:right;font-family:Arial,Helvetica,sans-serif;font-size:12px;line-height:1.5;color:#D5DDE5;">
        Internal assignment notice<br>{{{{ doc.name }}}}
      </td>
    </tr>
    <tr>
      <td colspan="2" style="padding:28px 28px 8px;font-size:16px;line-height:1.6;">
        <p style="margin:0 0 16px;">Dear team member,</p>
        <p style="margin:0 0 8px;font-family:Arial,Helvetica,sans-serif;font-size:18px;line-height:1.3;color:{NAVY};font-weight:bold;">{heading}</p>
        <p style="margin:0 0 16px;">{lead}</p>
        <p style="margin:0;">This notice is issued to every active member of <strong>{{{{ doc.assignment_group or "the Help Desk" }}}}</strong>. Please treat it as an official work instruction and quote the ticket number in any further internal correspondence.</p>
      </td>
    </tr>
    <tr>
      <td colspan="2" style="padding:16px 28px 8px;">
        <p style="margin:0 0 8px;font-family:Arial,Helvetica,sans-serif;font-size:12px;letter-spacing:0.08em;color:{MUTED};">TICKET RECORD</p>
        <table role="presentation" cellpadding="0" cellspacing="0" width="100%" style="border-top:1px solid {RULE};border-left:1px solid {RULE};border-right:1px solid {RULE};">
          {rows}
        </table>
      </td>
    </tr>
    <tr>
      <td colspan="2" style="padding:20px 28px 8px;">
        <p style="margin:0 0 8px;font-family:Arial,Helvetica,sans-serif;font-size:12px;letter-spacing:0.08em;color:{MUTED};">DESCRIPTION</p>
        <div style="padding:12px 14px;border:1px solid {RULE};font-size:14px;line-height:1.6;">{{{{ (doc.description or "No description was provided.") | safe }}}}</div>
      </td>
    </tr>
    <tr>
      <td colspan="2" style="padding:20px 28px 8px;font-size:16px;line-height:1.6;">
        <p style="margin:0 0 8px;font-family:Arial,Helvetica,sans-serif;font-size:12px;letter-spacing:0.08em;color:{MUTED};">ACTION REQUIRED</p>
        <p style="margin:0 0 16px;">{action_text}</p>
        <p style="margin:0 0 16px;"><a href="{{{{ frappe.utils.get_url('/app/service-ticket/' ~ doc.name) }}}}" style="font-family:Arial,Helvetica,sans-serif;display:inline-block;background:{NAVY};color:#ffffff;text-decoration:none;font-size:14px;font-weight:bold;padding:12px 18px;">Open this ticket</a></p>
        <p style="margin:0;">Yours faithfully,<br><strong>AnantDV Help Desk</strong><br>Service Operations</p>
      </td>
    </tr>
    <tr>
      <td colspan="2" style="padding:14px 28px;background:{PAPER};border-top:1px solid {RULE};font-family:Arial,Helvetica,sans-serif;font-size:11px;line-height:1.5;color:{MUTED};">
        AnantDV Help Desk. This is an internal notice for members of the assignment group named above. It is not customer correspondence.
      </td>
    </tr>
  </table>
</div>
"""


HELPDESK_SUBJECT = "AnantDV Help Desk: {{ doc.name }} — {{ doc.subject or 'New service ticket' }}"
HELPDESK_MESSAGE = helpdesk_notice(
	"New service ticket",
	"A service ticket has been registered and placed with {{ doc.assignment_group or 'the Help Desk' }}. "
	"The record below is the official copy of the ticket as it stands.",
)

CUSTOMER_NOTICES = {
	"Service Ticket - Status Changed": (STATUS_SUBJECT, STATUS_MESSAGE),
	"Service Ticket Email Acknowledgement": (CREATED_SUBJECT, CREATED_MESSAGE),
	"Service Ticket - New": (HELPDESK_SUBJECT, HELPDESK_MESSAGE),
}


def render_letter(subject: str, message: str, doc, **context) -> tuple[str, str]:
	context["doc"] = doc
	return (
		frappe.render_template(subject, context).strip(),
		frappe.render_template(message, context),
	)


def publish_customer_notices() -> None:
	"""Write the official letters onto the help desk notifications."""
	if not frappe.db.exists("DocType", "Notification"):
		return
	for name, (subject, message) in CUSTOMER_NOTICES.items():
		if not frappe.db.exists("Notification", name):
			continue
		current_subject, current_message, enabled = frappe.db.get_value(
			"Notification", name, ["subject", "message", "enabled"]
		)
		# The duplicate acknowledgement and the role-wide new-ticket notice stay off.
		# The desk letter is sent to the ticket's own assignment group.
		enabled_value = 0 if name in {"Service Ticket Email Acknowledgement", "Service Ticket - New"} else enabled
		if current_subject == subject and current_message == message and enabled == enabled_value:
			continue
		frappe.db.set_value(
			"Notification",
			name,
			{"subject": subject, "message": message, "enabled": enabled_value},
			update_modified=False,
		)
	_enable_customer_ticket_notice()
	_skip_open_on_status_mail()
	_limit_status_mail_to_customer()
	frappe.db.commit()


def _enable_customer_ticket_notice() -> None:
	"""The first customer letter says the ticket has been received."""
	name = "Customer ticket"
	if not frappe.db.exists("Notification", name):
		return
	current_subject, current_message, enabled = frappe.db.get_value(
		"Notification", name, ["subject", "message", "enabled"]
	)
	updates = {}
	if current_subject != RECEIVED_SUBJECT:
		updates["subject"] = RECEIVED_SUBJECT
	if current_message != RECEIVED_MESSAGE:
		updates["message"] = RECEIVED_MESSAGE
	if not enabled:
		updates["enabled"] = 1
	if updates:
		frappe.db.set_value("Notification", name, updates, update_modified=False)
	_ensure_document_recipients(name, ("contact_email", "reported_by"))
	frappe.client_cache.delete_value("notifications::Service Ticket")


def _skip_open_on_status_mail() -> None:
	"""The opened letter is sent on its own. The generic status mail does not repeat it."""
	name = "Service Ticket - Status Changed"
	if not frappe.db.exists("Notification", name):
		return
	condition = 'doc.status != "Open"'
	if frappe.db.get_value("Notification", name, "condition") == condition:
		return
	frappe.db.set_value("Notification", name, "condition", condition, update_modified=False)
	frappe.client_cache.delete_value("notifications::Service Ticket")


def _limit_status_mail_to_customer() -> None:
	"""Status mail goes to this ticket's contact and creator. A role would reach every desk."""
	_ensure_document_recipients("Service Ticket - Status Changed", ("contact_email", "reported_by"), drop_roles=True)


def _ensure_document_recipients(name, fields, drop_roles=False) -> None:
	if not frappe.db.exists("Notification", name):
		return
	notice = frappe.get_doc("Notification", name)
	changed = False
	if drop_roles:
		for row in list(notice.recipients):
			if row.receiver_by_role:
				notice.remove(row)
				changed = True
	present = {row.receiver_by_document_field for row in notice.recipients}
	for fieldname in fields:
		if fieldname not in present:
			notice.append("recipients", {"receiver_by_document_field": fieldname})
			changed = True
	if changed:
		notice.save(ignore_permissions=True)
		frappe.client_cache.delete_value("notifications::Service Ticket")
