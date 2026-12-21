import frappe


def install_client_scripts():
    for definition in get_client_script_defaults():
        if not frappe.db.exists("Client Script", definition["name"]):
            frappe.get_doc({"doctype": "Client Script", **definition}).insert(
                set_name=definition["name"]
            )


def get_client_script_defaults():
    return frappe.get_file_json(
        frappe.get_app_path("dana_erp", "client_script_defaults.json")
    )


def update_client_script(previous, **changes):
    if not frappe.db.exists("Client Script", previous["name"]):
        return

    script = frappe.get_doc("Client Script", previous["name"])

    fields = ("dt", "view", "module", "enabled", "script")
    if any(script.get(field) != previous.get(field) for field in fields):
        return

    script.update(changes)
    script.save()


def get_print_format_defaults():
    return frappe.get_file_json(
        frappe.get_app_path("dana_erp", "print_format_defaults.json")
    )


def install_print_formats():
    """Seed customer-owned formats only on app installation."""
    for definition in get_print_format_defaults():
        name = definition["name"]
        if not frappe.db.exists("Print Format", name):
            frappe.get_doc({"doctype": "Print Format", **definition}).insert(set_name=name)
