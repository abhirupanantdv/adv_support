from ticket_system.config.dashboard import extend_dashboard


def get_data(data=None):
	return extend_dashboard(
		data or {},
		[
			{
				"label": "IT Service and Rental",
				"items": ["Customer Equipment", "Service Job", "Rental Equipment Replacement"],
			},
		],
		{"Customer Equipment": "asset", "Service Job": "asset", "Rental Equipment Replacement": "old_asset"},
	)
