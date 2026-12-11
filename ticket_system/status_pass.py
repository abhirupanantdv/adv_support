"""Signed links for the public ticket status card."""

import hashlib
import hmac
import re

from frappe.utils.password import get_encryption_key

TICKET_NAME = re.compile(r"^ST-\d{4}-\d+$")
PASS_TOKEN = re.compile(r"^(ST-\d{4}-\d+)~([0-9a-f]{32})$")


def make_status_pass(name):
    name = str(name or "").strip()
    if not TICKET_NAME.match(name):
        return ""
    return f"{name}~{_digest(name)}"


def read_status_pass(token):
    return _read_pass(token, "ticket-status")


def make_resolution_pass(name):
    name = str(name or "").strip()
    if not TICKET_NAME.match(name):
        return ""
    return f"{name}~{_digest(name, 'ticket-resolution')}"


def read_resolution_pass(token):
    return _read_pass(token, "ticket-resolution")


def _read_pass(token, purpose):
    match = PASS_TOKEN.match(str(token or "").strip())
    if not match:
        return ""
    name, digest = match.group(1), match.group(2)
    if not hmac.compare_digest(_digest(name, purpose), digest):
        return ""
    return name


def _digest(name, purpose="ticket-status"):
    key = get_encryption_key().encode()
    return hmac.new(key, f"{purpose}\n{name}".encode(), hashlib.sha256).hexdigest()[:32]
