# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and Contributors
# License: MIT. See LICENSE
"""frappe.client.get_count must only count records the user may list."""

import unittest

import frappe
from frappe.client import get_count

TAG = "GETCOUNTPERM"
USER_A = "getcount-perm-a@example.com"
USER_B = "getcount-perm-b@example.com"


def _make_user(email, user_type="System User"):
	if frappe.db.exists("User", email):
		return
	user = frappe.get_doc(
		{
			"doctype": "User",
			"email": email,
			"first_name": f"{TAG} {email.split('@')[0]}",
			"user_type": user_type,
			"send_welcome_email": 0,
		}
	)
	user.flags.ignore_permissions = True
	user.insert()


class TestClientGetCount(unittest.TestCase):
	"""Everything runs inside one transaction that is rolled back in tearDown."""

	def setUp(self):
		frappe.set_user("Administrator")
		_make_user(USER_A)
		_make_user(USER_B)

		# ToDo: non-managers only see ToDos allocated to / assigned by them
		self.todo_b = frappe.get_doc(
			{"doctype": "ToDo", "description": f"{TAG} secret 1HGCM82633A", "allocated_to": USER_B}
		).insert(ignore_permissions=True)

		# Note: private notes are visible to their owner only; seen_by is a child table
		frappe.set_user(USER_B)
		self.note_b = frappe.get_doc(
			{
				"doctype": "Note",
				"title": f"{TAG} private note",
				"public": 0,
				"content": "x",
				"seen_by": [{"user": USER_B}],
			}
		).insert(ignore_permissions=True)
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_filter_cannot_probe_records_of_others(self):
		probe = [["description", "like", f"{TAG} secret 1HG%"]]

		frappe.set_user(USER_A)
		self.assertEqual(get_count("ToDo", filters=probe), 0)
		self.assertEqual(get_count("ToDo", filters={"name": self.todo_b.name}), 0)

		frappe.set_user(USER_B)
		self.assertEqual(get_count("ToDo", filters=probe), 1)

	def test_json_filters_and_distinct(self):
		probe = frappe.as_json([["description", "like", f"{TAG} secret%"]])
		frappe.set_user(USER_A)
		self.assertEqual(get_count("ToDo", filters=probe, distinct="1"), 0)
		frappe.set_user(USER_B)
		self.assertEqual(get_count("ToDo", filters=probe, distinct="1"), 1)

	def test_string_filters_are_not_run_as_sql(self):
		for user in (USER_A, USER_B, "Administrator"):
			frappe.set_user(user)
			for condition in ("1=1 or 1=1", "exists(select 1 from `tabUser`) or 1=0"):
				for filters in (condition, [condition], frappe.as_json([condition])):
					with self.subTest(user=user, filters=filters):
						# read as a document name
						self.assertEqual(get_count("ToDo", filters=filters), 0)

				with self.subTest(user=user, condition=condition):
					self.assertRaises(
						frappe.ValidationError, get_count, "ToDo", filters=[[condition, "=", 1]]
					)

	def test_name_and_pair_filters(self):
		name = self.todo_b.name
		description = self.todo_b.description
		for filters in (
			name,
			[name],
			[name, "no such ToDo"],
			[["description", description]],
			[["name", name], {"description": description}],
			[name, ["ToDo", "description", "=", description]],
		):
			for value in (filters, frappe.as_json(filters)):
				for user, expected in ((USER_A, 0), (USER_B, 1), ("Administrator", 1)):
					frappe.set_user(user)
					with self.subTest(user=user, filters=value):
						self.assertEqual(get_count("ToDo", filters=value), expected)

	def test_null_means_not_set_and_blank_is_left_alone(self):
		def new_todo(**values):
			todo = frappe.get_doc(
				{"doctype": "ToDo", "description": f"{TAG} null", "allocated_to": USER_B}
			).insert(ignore_permissions=True)
			frappe.db.set_value("ToDo", todo.name, values)

		new_todo(date=None, reference_name=None)
		new_todo(date="2020-01-01", reference_name="X")

		def count(field, value):
			return get_count("ToDo", filters={"description": f"{TAG} null", field: value})

		for user in (USER_B, "Administrator"):
			frappe.set_user(user)
			for field in ("date", "reference_name"):
				with self.subTest(user=user, field=field):
					self.assertEqual(count(field, None), 1)
					self.assertEqual(count(field, ["=", None]), 1)
					self.assertEqual(count(field, ["!=", None]), 1)

		# `get_list` reads a blank date as today and a blank text value as blank or null
		frappe.set_user(USER_B)
		for field, value in (("date", ""), ("reference_name", "")):
			listed = frappe.get_list("ToDo", filters={"description": f"{TAG} null", field: value})
			with self.subTest(field=field):
				self.assertEqual(count(field, value), len(listed))
		self.assertEqual(count("date", ""), 0)

	def test_unknown_filter_field_is_rejected(self):
		frappe.set_user(USER_A)
		self.assertRaises(frappe.DataError, get_count, "ToDo", filters={"no_such_field": 1})

	def test_unrestricted_users_get_the_raw_count(self):
		filters = {"description": ["like", f"{TAG}%"]}
		raw = frappe.db.count("ToDo", filters)
		self.assertEqual(raw, 1)
		self.assertEqual(get_count("ToDo", filters=filters), raw)  # Administrator

		# a System Manager is not restricted on ToDo
		frappe.get_doc("User", USER_A).add_roles("System Manager")
		frappe.set_user(USER_A)
		self.assertEqual(get_count("ToDo", filters=filters), raw)
		self.assertEqual(get_count("ToDo"), frappe.db.count("ToDo"))

	def test_cache_is_per_user(self):
		frappe.set_user(USER_A)
		frappe.cache().delete_value(f"doctype:count:Note::{USER_A}")
		frappe.cache().delete_value(f"doctype:count:Note::{USER_B}")
		count_a = get_count("Note", cache=1)
		frappe.set_user(USER_B)
		count_b = get_count("Note", cache=1)
		self.assertEqual(count_b, count_a + 1)  # B also sees the private note
		self.assertEqual(get_count("Note", cache=1), count_b)  # served from cache
		frappe.cache().delete_value(f"doctype:count:Note::{USER_A}")
		frappe.cache().delete_value(f"doctype:count:Note::{USER_B}")

	def test_child_table_needs_parent(self):
		frappe.set_user(USER_A)
		self.assertRaises(frappe.PermissionError, get_count, "Note Seen By")
		# a parent that does not hold this child table
		self.assertRaises(frappe.PermissionError, get_count, "Note Seen By", parent="ToDo")

	def test_child_rows_of_unreadable_parents_are_not_counted(self):
		filters = {"parent": self.note_b.name}

		frappe.set_user(USER_A)
		self.assertEqual(get_count("Note Seen By", filters=filters, parent="Note"), 0)
		self.assertEqual(
			get_count("Note Seen By", filters={"user": ["like", "getcount-perm-b%"]}, parent="Note"), 0
		)

		frappe.set_user(USER_B)
		self.assertEqual(get_count("Note Seen By", filters=filters, parent="Note"), 1)

		frappe.set_user("Administrator")
		self.assertEqual(get_count("Note Seen By", filters=filters, parent="Note"), 1)

	def test_shared_parent_only_exposes_its_own_child_rows(self):
		# Users have no role permission on Role Profile: a share is their only access
		frappe.set_user("Administrator")
		profiles = [
			frappe.get_doc(
				{"doctype": "Role Profile", "role_profile": f"{TAG} {i}", "roles": [{"role": "Guest"}] * rows}
			).insert(ignore_permissions=True)
			for i, rows in enumerate((1, 2))
		]
		frappe.set_user(USER_A)
		self.assertRaises(frappe.PermissionError, get_count, "Has Role", parent="Role Profile")

		frappe.set_user("Administrator")
		frappe.share.add("Role Profile", profiles[0].name, USER_A, notify=0)
		own_rows = frappe.db.count("Has Role", {"parenttype": "Role Profile", "parent": profiles[0].name})

		frappe.set_user(USER_A)
		self.assertEqual(get_count("Has Role", parent="Role Profile"), own_rows)
		self.assertEqual(
			get_count("Has Role", filters={"parent": profiles[1].name}, parent="Role Profile"), 0
		)

	def test_child_rows_of_other_parent_doctypes_are_not_counted(self):
		# Has Role is also a child table of User, Report, Page...
		frappe.get_doc("User", USER_A).add_roles("System Manager")
		expected = frappe.db.count("Has Role", {"parenttype": "Role Profile"})
		self.assertGreater(frappe.db.count("Has Role"), expected)

		frappe.set_user(USER_A)
		self.assertEqual(get_count("Has Role", parent="Role Profile"), expected)
		self.assertEqual(
			get_count("Has Role", filters={"parenttype": "User"}, parent="Role Profile"), 0
		)
