from __future__ import annotations

from ticket_system.services.dashboard.common import get_payload


def get_contract_dashboard(filters=None, force_refresh=False):
	return get_payload("contracts", filters, force_refresh)
