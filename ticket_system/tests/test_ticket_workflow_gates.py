from __future__ import annotations

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_to_date, get_datetime, now_datetime

from ticket_system.service_operations.services.acknowledgement import apply_acknowledgement, on_email_queue_update


class TestTicketWorkflowGates(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.customer = frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": "Gate Customer " + frappe.generate_hash(length=6),
				"customer_type": "Company",
			}
		).insert().name
		self.ticket_type = self._ticket_type()
		self.l2 = self._group("L2", None)
		self.l1 = self._group("L1", self.l2.name)
		self.previous_l1 = frappe.db.get_single_value("IT Service Settings", "default_l1_assignment_group")
		frappe.db.set_single_value("IT Service Settings", "default_l1_assignment_group", self.l1.name)

	def tearDown(self):
		frappe.db.set_single_value("IT Service Settings", "default_l1_assignment_group", self.previous_l1)
		frappe.set_user("Administrator")

	def test_sent_queue_sets_acknowledgement_time(self):
		ticket = self._ticket()
		frappe.db.set_value("Service Ticket", ticket.name, "status", "New", update_modified=False)
		sent_at = add_to_date(now_datetime(), minutes=-5)
		frappe.db.set_value(
			"Service Ticket",
			ticket.name,
			{"acknowledgement_queue": "EQ-GATE-ACK", "acknowledgement_applied": 0},
			update_modified=False,
		)
		on_email_queue_update(frappe._dict(name="EQ-GATE-ACK", status="Sent", modified=sent_at))
		ticket.reload()
		self.assertEqual(ticket.status, "Open")
		self.assertEqual(get_datetime(ticket.acknowledged_at), get_datetime(sent_at))
		self.assertFalse(ticket.first_response_datetime)

	def test_sent_queue_does_not_rewind_a_ticket_already_in_progress(self):
		ticket = self._ticket()
		sent_at = add_to_date(now_datetime(), minutes=-8)
		frappe.db.set_value(
			"Service Ticket",
			ticket.name,
			{
				"status": "Work In Progress",
				"acknowledged_at": None,
				"first_response_datetime": None,
				"acknowledgement_queue": "EQ-GATE-LATER",
				"acknowledgement_applied": 0,
				"details_decision": "Await Customer",
			},
			update_modified=False,
		)
		apply_acknowledgement(ticket.name, sent_at)
		ticket.reload()
		self.assertEqual(ticket.status, "Work In Progress")
		self.assertEqual(get_datetime(ticket.acknowledged_at), get_datetime(sent_at))
		self.assertFalse(ticket.first_response_datetime)

	def test_leaving_open_stamps_first_response(self):
		ticket = self._ticket()
		self.assertEqual(ticket.status, "Open")
		self.assertFalse(ticket.first_response_datetime)
		before = now_datetime()
		ticket.status = "Awaiting Customer"
		ticket.save()
		ticket.reload()
		self.assertEqual(ticket.status, "Awaiting Customer")
		self.assertGreaterEqual(get_datetime(ticket.first_response_datetime), get_datetime(before))
		stamped = ticket.first_response_datetime
		ticket.status = "Assigned"
		ticket.save()
		ticket.reload()
		self.assertEqual(get_datetime(ticket.first_response_datetime), get_datetime(stamped))

	def test_new_ticket_is_queued_to_l1(self):
		ticket = self._ticket()
		self.assertEqual(ticket.assignment_group, self.l1.name)
		self.assertFalse(ticket.assigned_to)

	def test_escalation_requires_a_reason_and_manager_approval(self):
		ticket = self._ticket()
		ticket.assigned_to = "Administrator"
		ticket.save()
		self.assertRaises(frappe.ValidationError, ticket.request_escalation, "")
		ticket.request_escalation("The fault is beyond L1.")
		ticket.reload()
		self.assertEqual(ticket.escalation_state, "Pending Approval")
		self.assertEqual(ticket.assignment_group, self.l1.name)
		ticket.approve_escalation()
		ticket.reload()
		self.assertEqual(ticket.assignment_group, self.l2.name)
		self.assertEqual(ticket.escalation_state, "Approved")
		self.assertFalse(ticket.assigned_to)
		self.assertEqual(ticket.escalation_level, 1)

	def test_cancellation_requires_a_message_and_manager_approval(self):
		ticket = self._ticket()
		ticket.status = "Cancelled"
		self.assertRaises(frappe.ValidationError, ticket.save)
		ticket.reload()
		self.assertRaises(frappe.ValidationError, ticket.request_cancellation, "")
		ticket.request_cancellation("Raised in error.")
		ticket.reload()
		self.assertEqual(ticket.status, "Open")
		self.assertEqual(ticket.cancellation_state, "Pending Approval")
		ticket.approve_cancellation()
		ticket.reload()
		self.assertEqual(ticket.status, "Cancelled")
		self.assertEqual(ticket.cancellation_reason, "Raised in error.")

	def test_close_requires_customer_approval(self):
		ticket = self._resolved_ticket()
		self.assertRaises(frappe.ValidationError, ticket.close_ticket)
		ticket.decide_resolution("Approved")
		ticket.close_ticket()
		ticket.reload()
		self.assertEqual(ticket.status, "Closed")

	def test_rejected_resolution_reopens_the_same_ticket(self):
		ticket = self._resolved_ticket()
		original = ticket.name
		self.assertRaises(frappe.ValidationError, ticket.decide_resolution, "Rejected", "")
		ticket.reload()
		ticket.decide_resolution("Rejected", "The printer is still offline.")
		ticket.reload()
		self.assertEqual(ticket.name, original)
		self.assertEqual(ticket.status, "Reopen Requested")
		self.assertEqual(ticket.resolution_decision, "Rejected")

	def test_reopen_keeps_the_same_ticket_and_returns_to_l1_when_valid(self):
		ticket = self._resolved_ticket()
		original = ticket.name
		ticket.request_reopen("The fault came back.")
		ticket.reload()
		self.assertEqual(ticket.name, original)
		self.assertEqual(ticket.status, "Reopen Requested")
		self.assertEqual(frappe.db.count("Service Ticket", {"name": original}), 1)
		ticket.mark_reopen_valid()
		ticket.reload()
		self.assertEqual(ticket.name, original)
		self.assertEqual(ticket.status, "Work In Progress")
		self.assertEqual(ticket.assignment_group, self.l1.name)
		self.assertFalse(ticket.assigned_to)

	def test_missing_customer_blocks_progress_until_a_decision(self):
		ticket = frappe.get_doc(
			{
				"doctype": "Service Ticket",
				"subject": "Unknown sender",
				"ticket_type": self.ticket_type,
			}
		).insert()
		self.assertEqual(ticket.information_status, "Missing")
		ticket.status = "Assigned"
		ticket.save()
		ticket.status = "Work In Progress"
		self.assertRaises(frappe.ValidationError, ticket.save)
		ticket.reload()
		ticket.await_customer_details()
		ticket.reload()
		self.assertEqual(ticket.details_decision, "Await Customer")
		self.assertEqual(ticket.status, "Awaiting Customer")

	def test_pause_minutes_leave_a_desk_resolution_deadline(self):
		ticket = self._ticket()
		due = add_to_date(now_datetime(), hours=4)
		ticket.resolution_due = due
		self.assertFalse(ticket.acknowledged_at)
		ticket.status = "Awaiting Customer"
		ticket.save()
		self.assertTrue(ticket.sla_pause_started_at)
		ticket.sla_pause_started_at = add_to_date(now_datetime(), minutes=-30)
		ticket.status = "Assigned"
		ticket.save()
		self.assertGreaterEqual(int(ticket.paused_sla_minutes or 0), 29)
		self.assertEqual(get_datetime(ticket.resolution_due), get_datetime(due))

	def _ticket_type(self):
		options = [
			line.strip()
			for line in str(frappe.get_meta("Service Ticket").get_field("ticket_type").options or "").split("\n")
			if line.strip()
		]
		for preferred in ("Issue", "Service Request", "General Support", "Incident"):
			if preferred in options:
				return preferred
		return options[0]

	def _ticket(self):
		return frappe.get_doc(
			{
				"doctype": "Service Ticket",
				"customer": self.customer,
				"subject": "Gate ticket",
				"contact_email": "gate-customer@example.com",
				"ticket_type": self.ticket_type,
			}
		).insert()

	def _resolved_ticket(self):
		ticket = self._ticket()
		frappe.db.set_value(
			"Service Ticket",
			ticket.name,
			{"status": "Resolved", "resolution": "Fixed the fault", "resolution_decision": ""},
			update_modified=False,
		)
		ticket.reload()
		return ticket

	def _group(self, level, escalate_to):
		return frappe.get_doc(
			{
				"doctype": "ITSM Assignment Group",
				"group_name": f"Gate {level} {frappe.generate_hash(length=6)}",
				"support_level": level,
				"escalate_to": escalate_to,
				"manager": "Administrator",
				"active": 1,
			}
		).insert()
