# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and Contributors
# License: MIT. See LICENSE
"""Listing a child table must only return rows of parent documents the user may list."""

import unittest

import frappe
from frappe import client
from frappe.desk import reportview

TAG = "CHILDPERM"
OWNER = "childperm-owner@example.com"
OTHER = "childperm-other@example.com"


class TestChildTablePermissions(unittest.TestCase):
	"""Everything runs inside one transaction that is rolled back in tearDown."""

	def setUp(self):
		self.form_dict = frappe.local.form_dict
		frappe.set_user("Administrator")
		for email in (OWNER, OTHER):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": email,
					"first_name": TAG,
					"user_type": "System User",
					"send_welcome_email": 0,
				}
			).insert(ignore_permissions=True)

		# private notes are visible to their owner only; seen_by is a child table
		frappe.set_user(OWNER)
		self.note = frappe.get_doc(
			{"doctype": "Note", "title": TAG, "public": 0, "content": "x", "seen_by": [{"user": OWNER}]}
		).insert(ignore_permissions=True)
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.local.form_dict = self.form_dict
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def list_through_reportview(self, doctype, parent_doctype, **kwargs):
		frappe.local.form_dict = frappe._dict(
			doctype=doctype, parent_doctype=parent_doctype, fields='["name", "parent"]', **kwargs
		)
		return reportview.get_list()

	def test_rows_follow_the_parent_document(self):
		filters = {"parent": self.note.name}
		for user, expected in ((OWNER, 1), (OTHER, 0), ("Administrator", 1)):
			with self.subTest(user=user):
				frappe.set_user(user)
				rows = client.get_list("Note Seen By", filters=filters, parent="Note")
				self.assertEqual(len(rows), expected)
				value = client.get_value("Note Seen By", "user", filters=filters, parent="Note")
				self.assertEqual(value.get("user"), OWNER if expected else None)
				rows = self.list_through_reportview("Note Seen By", "Note", filters=frappe.as_json(filters))
				self.assertEqual(len(rows), expected)

	def test_or_filters_do_not_widen_the_result(self):
		frappe.set_user(OTHER)
		rows = client.get_list(
			"Note Seen By",
			or_filters=[["user", "=", OWNER], ["parent", "=", self.note.name]],
			parent="Note",
		)
		self.assertEqual(rows, [])

	def test_shared_parent_only_exposes_its_own_rows(self):
		# users have no role permission on Role Profile: a share is their only access
		shared, private = (
			frappe.get_doc(
				{"doctype": "Role Profile", "role_profile": f"{TAG} {i}", "roles": [{"role": "Guest"}]}
			).insert(ignore_permissions=True)
			for i in range(2)
		)
		frappe.share.add("Role Profile", shared.name, OTHER, notify=0)

		frappe.set_user(OTHER)
		rows = client.get_list("Has Role", fields=["parent"], parent="Role Profile", limit_page_length=0)
		self.assertEqual({row.parent for row in rows}, {shared.name})

	def test_rows_of_other_parent_doctypes_are_left_out(self):
		# Has Role is also a child table of User, Report, Page...
		frappe.get_doc("User", OTHER).add_roles("System Manager")
		expected = frappe.db.count("Has Role", {"parenttype": "Role Profile"})

		frappe.set_user(OTHER)
		rows = client.get_list("Has Role", fields=["parenttype"], parent="Role Profile", limit_page_length=0)
		self.assertEqual(len(rows), expected)
		self.assertLessEqual({row.parenttype for row in rows}, {"Role Profile"})
