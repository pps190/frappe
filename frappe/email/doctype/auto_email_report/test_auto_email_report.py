# Copyright (c) 2015, Frappe Technologies and Contributors
# License: MIT. See LICENSE
import json
import re
from unittest.mock import patch

import frappe
from frappe.email.doctype.auto_email_report.auto_email_report import make_links
from frappe.tests.utils import FrappeTestCase
from frappe.utils import add_to_date, fmt_money, get_link_to_form, today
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

	def test_total_row_currency(self):
		def total(*currencies, label="Total"):
			columns = [
				frappe._dict(fieldname="currency", fieldtype="Data"),
				frappe._dict(fieldname="amount", fieldtype="Currency", options="currency"),
			]
			rows = [frappe._dict(currency=currency, amount=amount) for currency, amount in currencies]
			rows.append(frappe._dict(currency=label, amount=30))
			return make_links(columns, rows, has_total_row=True)[1][-1].amount

		self.assertEqual(total(("EUR", 10), ("EUR", 20)), fmt_money(30, currency="EUR"))
		# The first column of the total row has the text "Total", another one is empty
		self.assertEqual(total(("EUR", 10), ("EUR", 20), label=""), fmt_money(30, currency="EUR"))
		self.assertEqual(total(("EUR", 10), ("USD", 20)), fmt_money(30))
		# A row without an amount adds nothing to the total
		self.assertEqual(total(("EUR", 30), ("USD", 0)), fmt_money(30, currency="EUR"))
		# A row without a currency is shown in the default one
		default = frappe.db.get_default("currency")
		other = "EUR" if default != "EUR" else "USD"
		self.assertEqual(total((None, 10), (None, 20)), fmt_money(30, currency=default))
		self.assertEqual(total((None, 10), (other, 20)), fmt_money(30))

	def test_total_row_of_report(self):
		report = frappe.get_doc(
			doctype="Report",
			report_name="_Test Total Row Currency",
			ref_doctype="ToDo",
			report_type="Query Report",
			is_standard="No",
			add_total_row=1,
			query="""select 'EUR' as "currency:Data:100", 1000 as "amount:Currency/currency:100"
				union all select 'USD', 2000""",
		).insert()
		email = frappe.get_doc(
			doctype="Auto Email Report",
			report=report.name,
			report_type="Query Report",
			user="Administrator",
			format="HTML",
			filters="{}",
		)

		content = email.get_report_content()
		self.assertIn(fmt_money(1000, currency="EUR"), content)
		self.assertIn(fmt_money(2000, currency="USD"), content)
		self.assertRegex(content, r">\s*" + re.escape(fmt_money(3000)) + r"\s*<")

		report.db_set("add_total_row", 0)
		self.assertNotIn(fmt_money(3000), email.get_report_content())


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
