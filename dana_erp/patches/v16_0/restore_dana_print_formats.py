import hashlib
import json

import frappe

from dana_erp.install import get_print_format_defaults

# Signatures of the layouts shipped before 16.1.1. Never use a site's modified
# timestamp to infer ownership: fixture imports can reset it to an earlier date.
PREVIOUS = {
    "Buyers PO Print format DSIL": "461fc8b4388bfa5077d8922657e93a55838444154648310a22106d1bc2151ea8",
    "DANA JOB CARD": "bc51fbcb2114e6d4ec8dfe5b43b7e3b54990900522a878d7abb274afc97fd07d",
    "Dana PI": "a8a502ff412ed5b78b991ba48171a54a14a0bd97b8e5bd231e3601ba7134e0d7",
    "Dana PI-2": "6086e84b02e6ba68fa3a0a85f909880cb0201a1e16bb10dfaf31e8594f650e33",
    "Dana Quo-2": "3a0bdf362ec45472305968cb20ea223e89548311814335fd72408f89929ee3dc",
    "Delivery Note": "e9fe68b5e8507ad516b52615d24c599c9842f7107ee896f64b63f7d99d526b46",
    "Delivery Note- wo Batch id": "1632d5210e31f80443d8ae33935e2fb5a4d18d715a2d0fbeabc8ff8376d5a997",
    "Kiran DN 2K25 Final": "e96d267a88880df8faa098d06f613633cb494306719cc41f7b9c2aaf59c6cb90",
    "Kiran TI 2k25 Final": "49b644a4bc81a50af829e25cb9fa3a87814a78dfafa0ebb692c572d4a8569ded",
    "PO without Reqd by Date": "7ac1e5347a4e082789a10adea063949b9b51779716282242b4104d45bf56425e",
    "SALES CONTRACT - DSI - EXPORT": "636130a62fb10a651b9cf40e8368721f33198067cabf7751416716e53c1397df",
    "Stamp PI": "a0d266661b756bfc00fd50c64ae5f205940d64364fce3969fbe5776be3777695",
    "TI 2k25": "b7ec3c72b84beb2057f89363458b1ddd298843c5e55b1baf32e7e3ee4fe2de3b",
}

# Only replace the fields needed to recover the original layout and binding.
LAYOUT = (
    "doc_type",
    "standard",
    "default_print_language",
    "show_section_headings",
    "format_data",
    "html",
    "css",
)


def signature(doc):
    fields = LAYOUT + (
        "module",
        "font",
        "custom_format",
        "print_format_type",
        "print_format_builder",
        "align_labels_right",
        "absolute_value",
        "line_breaks",
        "raw_printing",
        "raw_commands",
        "print_format_builder_beta",
        "draft_data",
        "classic_format_data",
    )
    values = {key: doc.get(key) or None for key in fields}
    # The classic builder reserializes this JSON on save.
    if values["format_data"]:
        try:
            values["format_data"] = json.loads(values["format_data"])
        except ValueError:
            pass
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def execute():
    defaults = {row["name"]: row for row in get_print_format_defaults()}
    for name, previous in PREVIOUS.items():
        if not frappe.db.exists("Print Format", name):
            print(f"Print Format {name!r} is missing. Review manually.")
            continue

        doc = frappe.get_doc("Print Format", name, for_update=True)
        target = defaults[name]
        current = signature(doc)
        if current == signature(target):
            continue
        if current != previous:
            print(f"Kept site-specific Print Format {name!r}. Review manually.")
            continue

        # Preserve disabled, permissions, PDF settings and other site preferences.
        doc.update({key: target[key] for key in LAYOUT})
        doc.save()
