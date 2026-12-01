from ticket_system.analytics.reporting.reports import run


def execute(filters=None):
	return run("Subscription Billing Reconciliation", filters)
