import frappe

MIGRATED_CLIENT_SCRIPTS = ("Issue-Form", "Sales Invoice-Form")


def extend_bootinfo(bootinfo):
    # Desk loads Client Scripts as form configuration independently of read permissions.
    scripts = frappe.get_all(
        "Client Script", filters={"name": ("in", MIGRATED_CLIENT_SCRIPTS)}, fields=["name", "enabled"]
    )
    bootinfo.dana_retained_client_scripts = [
        script.name for script in scripts if script.enabled or script.name != "Sales Invoice-Form"
    ]


def retire_client_script(name, *, dt, script, view="Form", module=None):
    shipped = (dt, view, module, 1, script)
    current = frappe.db.get_value(
        "Client Script",
        name,
        ("dt", "view", "module", "enabled", "script"),
        for_update=True,
    )
    if current != shipped:
        return

    message_count = len(frappe.message_log)
    try:
        frappe.delete_doc("Client Script", name)
    except frappe.LinkExistsError:
        del frappe.message_log[message_count:]
