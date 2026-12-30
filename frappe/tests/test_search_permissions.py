# Copyright (c) 2026, Frappe Technologies Pvt. Ltd. and Contributors
# License: MIT. See LICENSE
"""A search must only return documents the user may list, also when a Link Field ignores User Permissions."""

import unittest

import frappe
from frappe.desk.search import search_link, search_widget
from frappe.permissions import add_permission, add_user_permission, update_permission_property

TAG = "SEARCHPERM"
STAFF = "searchperm-staff@example.com"
OTHER = "searchperm-other@example.com"
PORTAL = "searchperm-portal@example.com"


class TestSearchPermissions(unittest.TestCase):
	"""Everything runs inside one transaction that is rolled back after each test."""

	def setUp(self):
		self.addCleanup(self.undo)
		frappe.set_user("Administrator")
		for email, user_type in ((STAFF, "System User"), (OTHER, "System User"), (PORTAL, "Website User")):
			user = frappe.get_doc(
				{
					"doctype": "User",
					"email": email,
					"first_name": TAG,
					"user_type": user_type,
					"send_welcome_email": 0,
				}
			).insert(ignore_permissions=True)
			if user_type == "System User":
				user.add_roles("Report Manager")
			self.assertEqual(frappe.db.get_value("User", email, "user_type"), user_type)

		# users have no role permission on Role Profile
		self.shared, self.private = (
			frappe.get_doc(
				{"doctype": "Role Profile", "role_profile": f"{TAG} {i}", "roles": [{"role": "Guest"}]}
			)
			.insert(ignore_permissions=True)
			.name
			for i in range(2)
		)

	def undo(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		frappe.clear_cache(doctype="Role Profile")
		for user in (STAFF, OTHER, PORTAL):
			frappe.clear_cache(user=user)

	def search(self, doctype, txt="", **kwargs):
		search_widget(doctype, txt, page_length=1000, **kwargs)
		return {row[0] for row in frappe.response.pop("values")}

	def search_as(self, user, doctype, txt="", **kwargs):
		"""(normal search, search of a Link Field that ignores User Permissions)"""
		frappe.set_user(user)
		return (
			self.search(doctype, txt, **kwargs),
			self.search(doctype, txt, ignore_user_permissions=1, **kwargs),
		)

	def test_staff_can_ignore_user_permissions(self):
		add_user_permission("Country", "Canada", STAFF)
		normal, ignored = self.search_as(STAFF, "Country")
		self.assertEqual(normal, {"Canada"})
		self.assertEqual(len(ignored), frappe.db.count("Country"))

		search_link("Country", "Germany", ignore_user_permissions=1)
		self.assertEqual([row["value"] for row in frappe.response.pop("results")], ["Germany"])

	def test_website_user_gets_the_list(self):
		add_user_permission("Country", "Canada", PORTAL)
		self.assertEqual(self.search_as(PORTAL, "Country"), ({"Canada"}, {"Canada"}))

	def test_shared_documents(self):
		for user in (STAFF, PORTAL):
			with self.subTest(user=user):
				frappe.set_user(user)
				for flag in (0, 1):
					self.assertRaises(
						frappe.PermissionError, self.search, "Role Profile", TAG, ignore_user_permissions=flag
					)
				frappe.set_user("Administrator")
				frappe.share.add("Role Profile", self.shared, user, notify=0)
				self.assertEqual(self.search_as(user, "Role Profile", TAG), ({self.shared}, {self.shared}))

	def test_a_role_for_every_document(self):
		add_permission("Role Profile", "Report Manager", 0)
		frappe.local.role_permissions = {}
		both = {self.shared, self.private}
		self.assertEqual(self.search_as(OTHER, "Role Profile", TAG), (both, both))

	def test_a_role_for_own_documents_only(self):
		add_permission("Role Profile", "Report Manager", 0)
		update_permission_property("Role Profile", "Report Manager", 0, "if_owner", 1)
		frappe.local.role_permissions = {}
		frappe.db.set_value("Role Profile", self.private, "owner", STAFF)
		self.assertEqual(self.search_as(STAFF, "Role Profile", TAG), ({self.private}, {self.private}))
		self.assertEqual(self.search_as(OTHER, "Role Profile", TAG), (set(), set()))

	def test_permission_query_conditions_apply(self):
		# private notes are visible to their owner only
		frappe.set_user(OTHER)
		note = frappe.get_doc({"doctype": "Note", "title": TAG, "public": 0}).insert(ignore_permissions=True)
		self.assertEqual(self.search_as(OTHER, "Note", TAG), ({note.name}, {note.name}))
		self.assertEqual(self.search_as(STAFF, "Note", TAG), (set(), set()))

	def test_extra_fields(self):
		frappe.set_user(STAFF)
		search_widget("Country", "Canada", filter_fields='["code"]', as_dict=True)
		self.assertEqual([(row.name, row.code) for row in frappe.response.pop("values")], [("Canada", "ca")])
		for fieldname in ("code`, `tabUser`.`email", "tabUser.email", "count(*)", "code as x"):
			with self.subTest(fieldname=fieldname):
				self.assertRaises(
					frappe.DataError,
					search_widget,
					"Country",
					"",
					filter_fields=frappe.as_json([fieldname]),
				)
