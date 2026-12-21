from pathlib import Path

import frappe
from frappe.modules.patch_handler import executed


def execute():
    # Keep edits made after a successful run of the original patch.
    if executed("dana_erp.patches.v16_0.restore_dana_print_formats"):
        return

    layouts = frappe.get_file_json(Path(__file__).with_suffix(".json"))
    for name, fields in layouts.items():
        if not frappe.db.exists("Print Format", name):
            print(f"Skipping missing Print Format {name!r}")
            continue

        doc = frappe.get_doc("Print Format", name)
        if "format_data" in fields:
            # Use the site's PDF engine unless the conversion saved the original choice.
            if doc.print_format_builder_beta:
                doc.pdf_generator = None
            if doc.get("classic_format_data"):
                from frappe.printing.doctype.print_format.classic_converter import restore_classic_format

                restore_classic_format(doc)
            doc.print_format_builder = 1
            doc.print_format_builder_beta = 0

        doc.update(fields)
        doc.save()
