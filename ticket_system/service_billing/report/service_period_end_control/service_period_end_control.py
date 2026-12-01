from ticket_system.analytics.reporting.reports import run


def execute(filters=None):
	return run("Service Period End Control", filters)
