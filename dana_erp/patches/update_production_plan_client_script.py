from pathlib import Path

import frappe

from dana_erp.install import get_client_script_defaults, update_client_script


def execute():
    previous = frappe.get_file_json(
        Path(__file__).parent
        / "v16_0"
        / "production_plan_client_script_before_book_rm_fix.json"
    )
    definition = next(
        definition
        for definition in get_client_script_defaults()
        if definition["name"] == previous["name"]
    )
    update_client_script(previous, script=definition["script"])
