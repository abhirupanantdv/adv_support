from ticket_system.analytics.reporting.reports import run


def execute(filters=None):
	return run("Recurring Billing Control", filters)
