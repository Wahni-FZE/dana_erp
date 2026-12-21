from pathlib import Path

import frappe


def execute():
    layouts = frappe.get_file_json(Path(__file__).with_suffix(".json"))
    for name, fields in layouts.items():
        if not frappe.db.exists("Print Format", name):
            print(f"Skipping missing Print Format {name!r}")
            continue

        doc = frappe.get_doc("Print Format", name)
        doc.update(fields)
        doc.save()
