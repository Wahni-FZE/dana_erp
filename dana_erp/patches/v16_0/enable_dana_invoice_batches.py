from dana_erp.install import update_client_script
from dana_erp.patches.move_sales_invoice_form_to_doctype_js import SHIPPED_SCRIPT


def execute():
    # V13–V15 shipped one extra line. Disable only the two known scripts, retaining
    # the record and leaving site-specific edits in control of their own forms.
    refresh = "\t\t\t    //frm.refresh()"
    legacy = SHIPPED_SCRIPT.replace(refresh, "\t\t\t    frappe.db.commit()\n" + refresh, 1)
    for source in (SHIPPED_SCRIPT, legacy):
        update_client_script(
            {
                "name": "Sales Invoice-Form",
                "dt": "Sales Invoice",
                "view": "Form",
                "enabled": 1,
                "script": source,
            },
            enabled=0,
        )
