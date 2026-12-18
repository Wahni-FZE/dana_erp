import frappe

REPORT = "DANA COIL STOCK"


def execute():
    # Frappe v16 reads this flag from the custom report itself.
    frappe.db.set_value(
        "Report",
        {
            "name": REPORT,
            "report_type": "Custom Report",
            "is_standard": "No",
            "reference_report": "Batch-Wise Balance History New",
            "prepared_report": 0,
        },
        "prepared_report",
        1,
    )
