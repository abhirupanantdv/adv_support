import frappe


def execute():
	if not frappe.db.exists("DocType", "Service Ticket"):
		return
	if not frappe.db.has_column("Service Ticket", "status"):
		return
	frappe.db.sql(
		"""
		update `tabService Ticket`
		set status = 'Work In Progress'
		where status = 'In Progress'
		"""
	)
