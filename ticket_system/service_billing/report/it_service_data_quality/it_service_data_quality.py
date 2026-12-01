from ticket_system.analytics.reporting.reports import run


def execute(filters=None):
	return run("IT Service Data Quality", filters)
