import frappe


def execute():
	"""Give `select` on User to Desk User instead of All on sites with custom User permissions.

	The standard permissions changed the same way, but they are ignored once a DocType has any
	Custom DocPerm.
	"""
	rule = {"parent": "User", "permlevel": 0, "if_owner": 0}
	name = frappe.db.get_value("Custom DocPerm", {**rule, "role": "All", "select": 1, "read": 0})
	if not name:
		return

	if frappe.db.exists("Custom DocPerm", {**rule, "role": "Desk User"}):
		frappe.db.delete("Custom DocPerm", {"name": name})
	else:
		frappe.db.set_value("Custom DocPerm", name, "role", "Desk User")

	frappe.clear_cache(doctype="User")
