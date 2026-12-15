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
		frappe.db.set_value(
			"Service Ticket",
			ticket.name,
			{"status": "New", "first_response_datetime": None},
			update_modified=False,
		)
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
		self.assertEqual(ticket.status, "Assigned")
		self.assertTrue(ticket.first_response_datetime)
		stamped = ticket.first_response_datetime
		ticket.hold_reason = "Waiting for the contact email."
		ticket.status = "Awaiting Customer"
		ticket.save()
		ticket.reload()
		self.assertEqual(get_datetime(ticket.first_response_datetime), get_datetime(stamped))
		frappe.db.set_value(
			"Service Ticket",
			ticket.name,
			{"status": "Open", "first_response_datetime": None},
			update_modified=False,
		)
		ticket.reload()
		before = now_datetime()
		ticket.hold_reason = "Waiting for the contact email."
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
		self.assertEqual(ticket.assigned_to, "Administrator")
		self.assertEqual(ticket.status, "Assigned")
		self.assertTrue(ticket.first_response_datetime)

	def test_escalation_requires_a_reason_and_manager_approval(self):
		next_manager = self._user("Next Manager")
		self.l2.manager = next_manager
		self.l2.save()
		ticket = self._ticket()
		ticket.assigned_to = "Administrator"
		ticket.save()
		self.assertRaises(frappe.ValidationError, ticket.request_escalation, "", "The fault is beyond L1.")
		self.assertRaises(frappe.ValidationError, ticket.request_escalation, "Checked the logs.", "")
		ticket.reload()
		self.assertEqual(ticket.assignment_group, self.l1.name)
		frappe.db.set_value("Service Ticket", ticket.name, "status", "Open", update_modified=False)
		ticket.reload()
		ticket.request_escalation("Checked the logs.", "The fault is beyond L1.")
		ticket.reload()
		self.assertEqual(ticket.status, "Assigned")
		self.assertEqual(ticket.assignment_group, self.l2.name)
		self.assertEqual(ticket.escalation_state, "Approved")
		self.assertEqual(ticket.assigned_to, next_manager)
		self.assertEqual(ticket.escalation_level, 1)
		self.assertEqual(ticket.escalation_reason, "The fault is beyond L1.")
		self.assertEqual(len(ticket.desk_handovers), 1)
		handover = ticket.desk_handovers[0]
		self.assertEqual(handover.user, "Administrator")
		self.assertEqual(handover.help_desk, self.l1.name)
		self.assertEqual(handover.work_done, "Checked the logs.")
		self.assertEqual(handover.findings, "The fault is beyond L1.")
		self.assertEqual(handover.handed_to, self.l2.name)
		self._assert_hidden_from_customer(ticket, "Checked the logs.", "The fault is beyond L1.")

	def test_cancellation_requires_a_message_and_manager_approval(self):
		ticket = self._ticket()
		ticket.status = "Cancelled"
		self.assertRaises(frappe.ValidationError, ticket.save)
		ticket.reload()
		self.assertRaises(frappe.ValidationError, ticket.request_cancellation, "")
		ticket.request_cancellation("Raised in error.")
		ticket.reload()
		self.assertEqual(ticket.status, "Assigned")
		self.assertEqual(ticket.cancellation_state, "Pending Approval")
		ticket.approve_cancellation()
		ticket.reload()
		self.assertEqual(ticket.status, "Cancelled")
		self.assertEqual(ticket.cancellation_reason, "Raised in error.")

	def test_close_requires_customer_approval(self):
		ticket = self._resolved_ticket()
		self.assertRaises(frappe.ValidationError, ticket.close_ticket)
		ticket.decide_resolution("Approved")
		ticket.reload()
		self.assertEqual(ticket.resolution_decision, "Approved")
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
		self.assertEqual(ticket.assigned_to, "Administrator")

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
		ticket.await_customer_details("Need the site address before work can continue.")
		ticket.reload()
		self.assertEqual(ticket.details_decision, "Await Customer")
		self.assertEqual(ticket.status, "Awaiting Customer")

	def test_pause_minutes_leave_a_desk_resolution_deadline(self):
		ticket = self._ticket()
		due = add_to_date(now_datetime(), hours=4)
		ticket.resolution_due = due
		self.assertFalse(ticket.acknowledged_at)
		ticket.hold_reason = "Waiting for the customer to confirm the fault."
		ticket.status = "Awaiting Customer"
		ticket.save()
		self.assertTrue(ticket.sla_pause_started_at)
		ticket.sla_pause_started_at = add_to_date(now_datetime(), minutes=-30)
		ticket.status = "Assigned"
		ticket.save()
		self.assertGreaterEqual(int(ticket.paused_sla_minutes or 0), 29)
		self.assertEqual(get_datetime(ticket.resolution_due), get_datetime(due))

	def test_hold_requires_a_reason_each_time_it_starts(self):
		ticket = self._ticket()
		ticket.status = "Pending"
		self.assertRaises(frappe.ValidationError, ticket.save)
		ticket.reload()
		ticket.status = "Pending"
		ticket.hold_reason = "Waiting on the serial number."
		ticket.save()
		ticket.reload()
		self.assertEqual(ticket.status, "Pending")
		self.assertEqual(ticket.hold_reason, "Waiting on the serial number.")
		self.assertEqual(self._hold_comments(ticket.name, "Pending"), ["Waiting on the serial number."])

		ticket.subject = "Gate ticket updated"
		ticket.save()
		ticket.reload()
		self.assertEqual(self._hold_comments(ticket.name, "Pending"), ["Waiting on the serial number."])

		ticket.status = "Assigned"
		ticket.save()
		ticket.reload()
		ticket.hold_reason = ""
		ticket.status = "Pending"
		self.assertRaises(frappe.ValidationError, ticket.save)
		ticket.reload()
		ticket.status = "Pending"
		ticket.hold_reason = "The customer still has not sent the log."
		ticket.save()
		ticket.reload()
		self.assertEqual(
			self._hold_comments(ticket.name, "Pending"),
			["Waiting on the serial number.", "The customer still has not sent the log."],
		)

		ticket.hold_reason = ""
		ticket.status = "Awaiting Parts"
		self.assertRaises(frappe.ValidationError, ticket.save)
		ticket.reload()
		ticket.status = "Awaiting Parts"
		ticket.hold_reason = "The replacement board is not in stock."
		ticket.save()
		ticket.reload()
		self.assertEqual(ticket.status, "Awaiting Parts")
		self.assertEqual(
			self._hold_comments(ticket.name, "Awaiting Parts"),
			["The replacement board is not in stock."],
		)
		self.assertEqual(
			self._hold_comments(ticket.name, "Pending"),
			["Waiting on the serial number.", "The customer still has not sent the log."],
		)

	def test_member_accepts_a_manager_held_ticket(self):
		member = self._user("Desk Member")
		self._add_member(self.l1, member)
		ticket = self._ticket()
		self.assertEqual(ticket.assigned_to, "Administrator")
		self.assertEqual(ticket.status, "Assigned")
		frappe.set_user(member)
		ticket.accept_ticket()
		ticket.reload()
		self.assertEqual(ticket.assigned_to, member)
		self.assertEqual(ticket.status, "Assigned")
		self.assertTrue(
			frappe.db.exists(
				"Email Queue",
				{
					"reference_doctype": "Service Ticket",
					"reference_name": ticket.name,
					"message": ["like", "%has accepted this ticket%"],
				},
			)
		)

	def test_member_cannot_assign_someone_else_or_take_an_owned_ticket(self):
		member = self._user("Desk Member")
		other = self._user("Other Member")
		self._add_member(self.l1, member)
		self._add_member(self.l1, other)
		ticket = self._ticket()
		frappe.set_user(member)
		ticket.assigned_to = other
		self.assertRaises(frappe.PermissionError, ticket.save)
		ticket.reload()
		ticket.accept_ticket()
		ticket.reload()
		frappe.set_user(other)
		self.assertRaises(frappe.PermissionError, ticket.accept_ticket)
		ticket.reload()
		self.assertEqual(ticket.assigned_to, member)

	def test_member_with_a_manager_role_cannot_assign_someone_else(self):
		member = self._user("Desk Member")
		other = self._user("Other Member")
		member_doc = frappe.get_doc("User", member)
		member_doc.append("roles", {"role": "System Manager"})
		member_doc.save(ignore_permissions=True)
		self._add_member(self.l1, member)
		self._add_member(self.l1, other)
		ticket = self._ticket()
		frappe.set_user(member)
		self.assertRaises(frappe.PermissionError, ticket.assign_to_member, other)
		ticket.reload()
		self.assertEqual(ticket.assigned_to, "Administrator")

	def test_manager_assigns_a_member(self):
		member = self._user("Desk Member")
		self._add_member(self.l1, member)
		ticket = self._ticket()
		ticket.assign_to_member(member)
		ticket.reload()
		self.assertEqual(ticket.assigned_to, member)
		self.assertEqual(ticket.status, "Assigned")

	def test_outsider_cannot_assign_the_ticket(self):
		outsider = self._user("Outsider")
		ticket = self._ticket()
		frappe.set_user(outsider)
		ticket.assigned_to = outsider
		self.assertRaises(frappe.ValidationError, ticket.save)
		ticket.reload()
		self.assertEqual(ticket.assigned_to, "Administrator")

	def test_escalation_releases_the_previous_group(self):
		member = self._user("Desk Member")
		next_manager = self._user("Next Manager")
		self._add_member(self.l1, member)
		self.l2.manager = next_manager
		self.l2.save()
		ticket = self._ticket()
		frappe.set_user(member)
		ticket.accept_ticket()
		ticket.reload()
		frappe.set_user("Administrator")
		self.assertRaises(
			frappe.PermissionError, ticket.request_escalation, "Checked the logs.", "The fault is beyond L1."
		)
		ticket.reload()
		self.assertEqual(ticket.assignment_group, self.l1.name)
		self.assertEqual(ticket.assigned_to, member)
		frappe.set_user(member)
		ticket.request_escalation("Checked the logs.", "The fault is beyond L1.")
		ticket.reload()
		self.assertEqual(ticket.assignment_group, self.l2.name)
		self.assertEqual(ticket.assigned_to, next_manager)
		self.assertEqual(ticket.escalation_state, "Approved")
		frappe.set_user(member)
		self.assertRaises(frappe.ValidationError, ticket.accept_ticket)

	def test_each_escalation_keeps_its_own_handover(self):
		l3_manager = self._user("Third Manager")
		l3 = self._group("L3", None)
		l3.manager = l3_manager
		l3.save()
		member = self._user("Desk Member")
		next_manager = self._user("Next Manager")
		self._add_member(self.l1, member)
		self.l2.escalate_to = l3.name
		self.l2.manager = next_manager
		self.l2.save()
		ticket = self._ticket()
		frappe.set_user(member)
		ticket.accept_ticket()
		ticket.reload()
		ticket.request_escalation("Checked the power supply.", "The fault is on the board.")
		ticket.reload()
		self.assertEqual(len(ticket.desk_handovers), 1)
		self.assertEqual(ticket.desk_handovers[0].user, member)
		self.assertEqual(ticket.desk_handovers[0].help_desk, self.l1.name)
		self.assertEqual(ticket.desk_handovers[0].handed_to, self.l2.name)
		frappe.set_user(next_manager)
		ticket.request_escalation("Replaced the board.", "Needs a firmware check.")
		ticket.reload()
		self.assertEqual(ticket.assignment_group, l3.name)
		self.assertEqual(len(ticket.desk_handovers), 2)
		self.assertEqual(ticket.desk_handovers[0].user, member)
		self.assertEqual(ticket.desk_handovers[0].work_done, "Checked the power supply.")
		self.assertEqual(ticket.desk_handovers[0].findings, "The fault is on the board.")
		self.assertEqual(ticket.desk_handovers[1].user, next_manager)
		self.assertEqual(ticket.desk_handovers[1].help_desk, self.l2.name)
		self.assertEqual(ticket.desk_handovers[1].work_done, "Replaced the board.")
		self.assertEqual(ticket.desk_handovers[1].findings, "Needs a firmware check.")
		self.assertEqual(ticket.desk_handovers[1].handed_to, l3.name)
		self._assert_hidden_from_customer(
			ticket,
			"Checked the power supply.",
			"The fault is on the board.",
			"Replaced the board.",
			"Needs a firmware check.",
		)
		self.assertTrue(
			frappe.db.exists(
				"Email Queue",
				{
					"reference_doctype": "Service Ticket",
					"reference_name": ticket.name,
					"message": ["like", "%Needs a firmware check%"],
				},
			)
		)

	def test_accepted_ticket_cannot_be_taken(self):
		member = self._user("Desk Member")
		other = self._user("Other Member")
		self._add_member(self.l1, member)
		self._add_member(self.l1, other)
		ticket = self._ticket()
		frappe.set_user(member)
		ticket.accept_ticket()
		ticket.reload()
		self.assertEqual(ticket.accepted_by, member)
		self.assertEqual(ticket.assigned_to, member)
		frappe.set_user(other)
		self.assertRaises(frappe.PermissionError, ticket.accept_ticket)
		ticket.reload()
		frappe.set_user("Administrator")
		self.assertRaises(frappe.PermissionError, ticket.assign_to_member, other)
		ticket.reload()
		ticket.assigned_to = other
		self.assertRaises(frappe.PermissionError, ticket.save)
		ticket.reload()
		self.assertEqual(ticket.assigned_to, member)
		self.assertEqual(ticket.accepted_by, member)

	def test_l3_form_does_not_read_the_assignment_group(self):
		from frappe.utils import nowdate

		from ticket_system.service_operations.services.workflow import queue_button_state

		l3_manager = self._user("L3 Manager")
		l3 = self._group("L3", None)
		l3.manager = l3_manager
		l3.save()
		technician = frappe.get_doc(
			{
				"doctype": "User",
				"email": f"l3-tech-{frappe.generate_hash(length=6)}@example.com",
				"first_name": "L3 Tech",
				"send_welcome_email": 0,
				"roles": [{"role": "ITSM Technician"}],
			}
		).insert(ignore_permissions=True)
		self._add_member(l3, technician.name)
		ticket = self._ticket()
		frappe.db.set_value(
			"Service Ticket",
			ticket.name,
			{"assignment_group": l3.name, "assigned_to": l3_manager},
			update_modified=False,
		)
		company = frappe.db.get_value("Company", {}, "name")
		gender = frappe.db.get_value("Gender", {}, "name")
		employee = frappe.get_doc(
			{
				"doctype": "Employee",
				"first_name": "L3 Tech",
				"employee_name": "L3 Tech",
				"company": company,
				"status": "Active",
				"gender": gender,
				"date_of_birth": "1990-01-01",
				"date_of_joining": nowdate(),
				"user_id": technician.name,
				"is_service_technician": 1,
				"available_for_assignment": 1,
			}
		).insert(ignore_permissions=True)
		frappe.get_doc(
			{
				"doctype": "Service Job",
				"service_ticket": ticket.name,
				"customer": self.customer,
				"job_type": "Onsite Support",
				"priority": "Medium",
				"assigned_technician": employee.name,
			}
		).insert(ignore_permissions=True)
		self.assertFalse(frappe.has_permission("ITSM Assignment Group", "read", doc=l3.name, user=technician.name))
		frappe.set_user(technician.name)
		self.assertRaises(frappe.PermissionError, lambda: frappe.client.get("ITSM Assignment Group", l3.name))
		self.assertEqual(queue_button_state(ticket.name), {"can_accept": True, "can_assign": False})

	def test_customer_cannot_read_handover_fields(self):
		meta = frappe.get_meta("Service Ticket")
		for fieldname in (
			"accepted_by",
			"escalation_state",
			"escalation_reason",
			"escalation_requested_by",
			"escalation_requested_at",
			"escalation_level",
			"escalated_at",
			"desk_handovers",
		):
			self.assertEqual(meta.get_field(fieldname).permlevel, 1)
		customer = self._user("Portal Customer")
		user = frappe.get_doc("User", customer)
		user.roles = []
		user.append("roles", {"role": "Customer"})
		user.save(ignore_permissions=True)
		frappe.set_user(customer)
		self.assertNotIn(1, frappe.get_meta("Service Ticket").get_permlevel_access("read"))

	def test_await_customer_requires_a_hold_reason(self):
		ticket = frappe.get_doc(
			{
				"doctype": "Service Ticket",
				"subject": "Unknown sender",
				"ticket_type": self.ticket_type,
			}
		).insert()
		self.assertRaises(frappe.ValidationError, ticket.await_customer_details, "")
		ticket.reload()
		self.assertNotEqual(ticket.status, "Awaiting Customer")
		ticket.await_customer_details("Need the site address before work can continue.")
		ticket.reload()
		self.assertEqual(ticket.status, "Awaiting Customer")
		self.assertEqual(ticket.hold_reason, "Need the site address before work can continue.")
		self.assertEqual(ticket.details_decision, "Await Customer")

	def _assert_hidden_from_customer(self, ticket, *texts):
		from ticket_system.api import _map_ticket

		comments = "\n".join(
			frappe.get_all(
				"Comment",
				filters={"reference_doctype": "Service Ticket", "reference_name": ticket.name, "comment_type": "Comment"},
				pluck="content",
			)
		)
		mapped = frappe.as_json(_map_ticket(ticket.as_dict(), []))
		for text in texts:
			self.assertNotIn(text, comments)
			self.assertNotIn(text, mapped)
		self.assertNotIn("desk_handovers", mapped)
		self.assertNotIn("escalation_reason", mapped)

	def test_each_ticket_mails_only_its_own_desk_and_its_creator(self):
		from ticket_system.service_operations.services.acknowledgement import send_opened_notice
		from ticket_system.service_operations.services.desk_mail import (
			_enable_customer_ticket_notice,
			_limit_status_mail_to_customer,
		)

		if frappe.db.exists("Notification", "Service Ticket - New"):
			frappe.db.set_value("Notification", "Service Ticket - New", "enabled", 0, update_modified=False)
		_enable_customer_ticket_notice()
		status_notice = frappe.get_doc("Notification", "Service Ticket - Status Changed")
		status_notice.append("recipients", {"receiver_by_role": "ITSM Service Desk User"})
		status_notice.save(ignore_permissions=True)
		_limit_status_mail_to_customer()
		frappe.client_cache.delete_value("notifications::Service Ticket")
		status_notice = frappe.get_doc("Notification", "Service Ticket - Status Changed")
		self.assertFalse(any(row.receiver_by_role for row in status_notice.recipients))
		self.assertEqual(frappe.db.get_value("Notification", "Service Ticket - New", "enabled"), 0)

		other_l1 = self._group("L1", self.l2.name)
		l1_manager = self._user("First Desk")
		other_manager = self._user("Second Desk")
		l2_manager = self._user("Third Desk")
		l1_member = self._user("First Member")
		other_member = self._user("Second Member")
		l2_member = self._user("Third Member")
		self.l1.manager = l1_manager
		self.l1.save()
		self._add_member(self.l1, l1_member)
		other_l1.manager = other_manager
		other_l1.save()
		self._add_member(other_l1, other_member)
		self.l2.manager = l2_manager
		self.l2.save()
		self._add_member(self.l2, l2_member)

		first = self._ticket_for(self.l1.name, "keeper@example.com", "maker@example.com")
		second = self._ticket_for(other_l1.name, "other-keeper@example.com", "other-maker@example.com")
		self.assertEqual(self._addresses(first.name, "%Assigned to your group%"), {l1_manager, l1_member})
		self.assertEqual(self._addresses(second.name, "%Assigned to your group%"), {other_manager, other_member})
		self.assertNotIn("maker@example.com", self._addresses(first.name, "%Assigned to your group%"))

		frappe.set_user(l1_member)
		first.accept_ticket()
		first.reload()
		first.request_escalation("Checked the logs.", "The fault is beyond L1.")
		frappe.set_user("Administrator")
		self.assertEqual(self._addresses(first.name, "%Escalated to your group%"), {l2_manager, l2_member})

		first.reload()
		first.status = "Work In Progress"
		first.save()
		status = self._addresses(first.name, "%has updated your request%")
		self.assertTrue({"keeper@example.com", "maker@example.com"} <= status)
		self.assertTrue(status.isdisjoint({other_manager, other_member, l2_manager, l2_member, l1_manager, l1_member}))

		received = self._addresses(first.name, "%Service request received%")
		self.assertEqual(received, {"keeper@example.com", "maker@example.com"})
		send_opened_notice(first)
		self.assertEqual(self._addresses(first.name, "%Service request opened%"), {"keeper@example.com", "maker@example.com"})

		same = self._ticket_for(self.l1.name, "same-person@example.com", "same-person@example.com")
		send_opened_notice(same)
		self.assertEqual(self._addresses(same.name, "%Service request opened%"), {"same-person@example.com"})

	def _addresses(self, ticket_name, message_like):
		from email.utils import parseaddr

		parents = frappe.get_all(
			"Email Queue",
			filters={
				"reference_doctype": "Service Ticket",
				"reference_name": ticket_name,
				"message": ["like", message_like],
			},
			pluck="name",
		)
		if not parents:
			return set()
		found = set()
		for raw in frappe.get_all(
			"Email Queue Recipient",
			filters={"parent": ["in", parents]},
			pluck="recipient",
		):
			email = (parseaddr(raw)[1] or raw or "").strip().lower()
			if email:
				found.add(email)
		return found

	def _ticket_for(self, group, contact, reported_by):
		return frappe.get_doc(
			{
				"doctype": "Service Ticket",
				"customer": self.customer,
				"subject": "Gate ticket",
				"contact_email": contact,
				"reported_by": reported_by,
				"assignment_group": group,
				"ticket_type": self.ticket_type,
			}
		).insert()

	def _hold_comments(self, ticket_name, status):
		prefix = f"Hold ({status}): "
		reasons = []
		for content in frappe.get_all(
			"Comment",
			filters={"reference_doctype": "Service Ticket", "reference_name": ticket_name, "comment_type": "Comment"},
			pluck="content",
			order_by="creation asc",
		):
			text = str(content or "")
			if prefix in text:
				reasons.append(text.split(prefix, 1)[1].strip())
		return reasons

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

	def _user(self, label):
		user = frappe.get_doc(
			{
				"doctype": "User",
				"email": f"{frappe.scrub(label)}-{frappe.generate_hash(length=6)}@example.com",
				"first_name": label,
				"send_welcome_email": 0,
				"roles": [{"role": "ITSM Service Desk User"}],
			}
		)
		user.insert(ignore_permissions=True)
		return user.name

	def _add_member(self, group, user):
		group.append("members", {"user": user, "active": 1})
		group.save()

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
