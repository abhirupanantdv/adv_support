from ticket_system.config.dashboard import extend_dashboard


def get_data(data=None):
	return extend_dashboard(
		data or {},
		[
			{"label": "IT Service", "items": ["Customer Equipment", "Service Job", "Equipment Meter Reading"]},
		],
		{"Customer Equipment": "serial_no", "Service Job": "serial_no", "Equipment Meter Reading": "serial_no"},
	)
