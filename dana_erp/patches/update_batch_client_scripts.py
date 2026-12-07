from pathlib import Path

import frappe

from dana_erp.install import get_client_script_defaults, update_client_script


def execute():
    previous_scripts = frappe.get_file_json(
        Path(__file__).parent / "v16_0" / "batch_client_scripts_before_lookup_fix.json"
    )
    defaults = {
        definition["name"]: definition for definition in get_client_script_defaults()
    }

    for previous in previous_scripts:
        if previous["name"] == "Pick List-Client":
            update_client_script(previous, enabled=0)
        else:
            update_client_script(previous, script=defaults[previous["name"]]["script"])
