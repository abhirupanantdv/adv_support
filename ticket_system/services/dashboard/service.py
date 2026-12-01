from __future__ import annotations

from ticket_system.services.dashboard.common import get_payload


def get_service_dashboard(filters=None, force_refresh=False):
	return get_payload("service", filters, force_refresh)
