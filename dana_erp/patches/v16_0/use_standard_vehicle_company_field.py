import frappe
from frappe.custom.doctype.custom_field.custom_field import delete_custom_fields


def execute():
    standard_field = {
        "parent": "Vehicle",
        "parenttype": "DocType",
        "fieldname": "company",
        "fieldtype": "Link",
        "options": "Company",
    }
    if frappe.db.exists("DocField", standard_field):
        # Both definitions share the same column. Keep its values and layout settings.
        delete_custom_fields({"Vehicle": ["company"]}, bypass_hooks=True)
