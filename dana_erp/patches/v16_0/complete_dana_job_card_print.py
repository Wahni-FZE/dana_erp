import json

import frappe


PRINT_CSS = """
.print-format .print-heading { margin-bottom: 6px; padding-bottom: 6px; }
.print-format .print-heading br { display: none; }
.print-format .print-heading .sub-heading { display: block; }
.print-format [data-fieldname="djc_notes"] .ql-editor img { max-width: 100%; }
""".strip()


def execute():
    if not frappe.db.exists("Print Format", "DANA JOB CARD"):
        return

    doc = frappe.get_doc("Print Format", "DANA JOB CARD")
    if doc.doc_type != "Dana Job Card" or doc.print_format_builder_beta or doc.custom_format:
        return

    layout = json.loads(doc.format_data or "[]")
    if not isinstance(layout, list) or not layout:
        return

    fields = {field.get("fieldname"): field for field in layout}
    if "salesman" in fields and "sales_person" not in fields:
        fields["salesman"].update(fieldname="sales_person", label="Sales Person")

    if "slitting_simple" not in fields and "slitting" in fields:
        layout.insert(layout.index(fields["slitting"]) + 1, {"fieldname": "slitting_simple"})

    # Slitting plans are often pasted into Notes as images, with no table rows.
    if "djc_notes" in fields:
        fields["djc_notes"]["nolabel"] = 1
    else:
        layout.append({"fieldtype": "Section Break"})
        layout.append({"fieldname": "djc_notes", "nolabel": 1})
    if "html_1" not in fields:
        layout.append({"fieldtype": "Section Break"})
        layout.append({"fieldname": "html_1"})

    if PRINT_CSS not in (doc.css or ""):
        doc.css = f"{doc.css or ''}\n{PRINT_CSS}".strip()

    doc.format_data = json.dumps(layout)
    doc.save()
