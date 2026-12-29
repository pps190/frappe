# Copyright (c) 2015, Frappe Technologies and Contributors
# License: MIT. See LICENSE
import json
from unittest.mock import patch

import frappe
from frappe.email.doctype.auto_email_report.auto_email_report import make_links
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_to_date, get_link_to_form, today
from frappe.utils.data import is_html

# test_records = frappe.get_test_records('Auto Email Report')


class TestAutoEmailReport(FrappeTestCase):
	def test_auto_email(self):
		frappe.delete_doc("Auto Email Report", "Permitted Documents For User")

		auto_email_report = get_auto_email_report()

		data = auto_email_report.get_report_content()

		self.assertTrue(is_html(data))
		self.assertTrue(str(get_link_to_form("Module Def", "Core")) in data)

		auto_email_report.format = "CSV"

		data = auto_email_report.get_report_content()
		self.assertTrue('"Language","Core"' in data)

		auto_email_report.format = "XLSX"

		data = auto_email_report.get_report_content()

	def test_dynamic_date_filters(self):
		auto_email_report = get_auto_email_report()

		auto_email_report.dynamic_date_period = "Weekly"
		auto_email_report.from_date_field = "from_date"
		auto_email_report.to_date_field = "to_date"

		auto_email_report.prepare_dynamic_filters()

		self.assertEqual(auto_email_report.filters["from_date"], add_to_date(today(), weeks=-1))
		self.assertEqual(auto_email_report.filters["to_date"], today())

	def test_currency_of_each_row(self):
		columns = [
			frappe._dict(fieldname="amount", fieldtype="Currency", options="currency"),
			frappe._dict(fieldname="plain", fieldtype="Currency"),
		]
		rows = [
			frappe._dict(amount=10, currency="EUR", plain=10),
			frappe._dict(amount=10, currency="USD", plain=10),
			frappe._dict(amount=10, plain=10),
		]
		default = frappe.format_value(10, columns[1])

		_columns, data = make_links(columns, rows)

		self.assertEqual(data[0].amount, frappe.format_value(10, columns[0], currency="EUR"))
		self.assertEqual(data[1].amount, frappe.format_value(10, columns[0], currency="USD"))
		self.assertNotEqual(data[0].amount, data[1].amount)
		# Without a currency in the row or the column, the default one is used
		self.assertEqual(data[2].amount, default)
		self.assertEqual([d.plain for d in data], [default] * 3)

	def test_currency_from_linked_document(self):
		"""Options such as Company:company:default_currency, where the link column comes first."""
		columns = [
			frappe._dict(fieldname="company", fieldtype="Link", options="Company"),
			frappe._dict(fieldname="amount", fieldtype="Currency", options="Company:company:default_currency"),
		]
		rows = [frappe._dict(company="_Test A", amount=10), frappe._dict(company="_Test B", amount=10)]
		currencies = {"_Test A": "EUR", "_Test B": "USD"}

		with patch.object(frappe, "get_cached_value", lambda doctype, name, field: currencies[name]):
			_columns, data = make_links(columns, rows)

		self.assertEqual(data[0].amount, frappe.format_value(10, columns[1], currency="EUR"))
		self.assertEqual(data[1].amount, frappe.format_value(10, columns[1], currency="USD"))


def get_auto_email_report():
	if not frappe.db.exists("Auto Email Report", "Permitted Documents For User"):
		auto_email_report = frappe.get_doc(
			dict(
				doctype="Auto Email Report",
				report="Permitted Documents For User",
				report_type="Script Report",
				user="Administrator",
				enabled=1,
				email_to="test@example.com",
				format="HTML",
				frequency="Daily",
				filters=json.dumps(dict(user="Administrator", doctype="DocType")),
			)
		).insert()
	else:
		auto_email_report = frappe.get_doc("Auto Email Report", "Permitted Documents For User")

	return auto_email_report
