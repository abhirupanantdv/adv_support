from ticket_system.analytics.reporting.reports import run


def execute(filters=None):
	return run("Meter Billing Control", filters)
