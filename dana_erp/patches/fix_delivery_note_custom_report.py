import json

import frappe

REPORT = "Delivery Note Custom Report"


def execute():
    saved = frappe.db.get_value(
        "Report",
        {
            "name": REPORT,
            "ref_doctype": "Delivery Note",
            "is_standard": "No",
            "report_type": "Custom Report",
            "reference_report": ["is", "not set"],
        },
        "json",
        for_update=True,
    )
    if not saved:
        return

    # The legacy report stores Report Builder fields instead of query report columns.
    try:
        settings = json.loads(saved)
    except json.JSONDecodeError:
        return

    if not isinstance(settings, dict) or "columns" in settings:
        return

    fields = settings.get("fields")
    if isinstance(fields, list) and ["name", "Delivery Note"] in fields:
        frappe.db.set_value("Report", REPORT, "report_type", "Report Builder")
