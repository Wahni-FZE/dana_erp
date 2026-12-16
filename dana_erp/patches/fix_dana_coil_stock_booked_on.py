import json

import frappe

REPORT = "DANA COIL STOCK"


def execute():
    saved = frappe.db.get_value(
        "Report",
        {
            "name": REPORT,
            "report_type": "Custom Report",
            "is_standard": "No",
            "reference_report": "Batch-Wise Balance History New",
        },
        "json",
        for_update=True,
    )
    if not saved:
        return

    try:
        config = json.loads(saved)
    except json.JSONDecodeError:
        return

    if isinstance(config, dict) and fix_booked_on_column(config):
        frappe.db.set_value(
            "Report", REPORT, "json", json.dumps(config, separators=(",", ":"))
        )


def fix_booked_on_column(config: dict) -> bool:
    # Frappe v16 fetches the Batch field by fieldname, ignoring the legacy field key.
    columns = config.get("columns")
    if not isinstance(columns, list):
        return False

    changed = False
    for column in columns:
        if not isinstance(column, dict):
            continue
        link = column.get("link_field")
        if isinstance(link, dict):
            link = link.get("fieldname")
        if (
            column.get("doctype") == "Batch"
            and link == "batch"
            and column.get("fieldname") == "booked_on_batch"
            and column.get("field", "booked_on") == "booked_on"
        ):
            column["fieldname"] = "booked_on"
            if column.get("id") == "booked_on_batch":
                column["id"] = "booked_on"
            changed = True
    return changed
