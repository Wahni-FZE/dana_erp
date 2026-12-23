import frappe


def execute():
    # Desk resolves a workspace before the DocType with the same route.
    legacy = {
        "name": "Supplier",
        "module": "Buying",
        "label": "Supplier",
        "title": ["is", "not set"],
        "for_user": ["is", "not set"],
        "public": 0,
        "content": "[]",
    }
    new_name = "Legacy Supplier Workspace"
    if not frappe.db.exists("Workspace", legacy) or frappe.db.exists("Workspace", new_name):
        return

    frappe.rename_doc("Workspace", "Supplier", new_name, show_alert=False, rebuild_search=False)
    frappe.db.set_value("Workspace", new_name, "title", new_name)
