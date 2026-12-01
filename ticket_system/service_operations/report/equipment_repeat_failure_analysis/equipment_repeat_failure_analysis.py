from ticket_system.analytics.reporting.reports import run


def execute(filters=None):
	return run("Equipment Repeat Failure Analysis", filters)
