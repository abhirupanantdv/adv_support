from ticket_system.analytics.reporting.reports import run


def execute(filters=None):
	return run("Customer Equipment Financial Summary", filters)
