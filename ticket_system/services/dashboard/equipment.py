from __future__ import annotations

from ticket_system.services.dashboard.common import get_payload


def get_equipment_dashboard(filters=None, force_refresh=False):
	return get_payload("equipment", filters, force_refresh)
