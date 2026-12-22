# -*- coding: utf-8 -*-
from __future__ import unicode_literals
#from . import xyz as _xyz
import frappe
import json
from frappe.utils import getdate

app_name = "dana_erp"
app_title = "Dana ERP"
app_publisher = "Fafadia Tech"
app_description = "Dana ERP Customisations"
app_icon = "octicon octicon-file-directory"
app_color = "grey"
app_email = "manan@fafadiatech.com"
app_license = "MIT"

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/dana_erp/css/dana.css"
# app_include_js = "/assets/dana_erp/js/dana.js"

# include js, css files in header of web template
# web_include_css = "/assets/dana_erp/css/dana.css"
# web_include_js = "/assets/dana_erp/js/dana.js"

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
doctype_js = {
    "Issue": "public/js/issue.js",
    "Sales Invoice": "public/js/sales_invoice.js",
}
extend_bootinfo = "dana_erp.dana.client_script.extend_bootinfo"
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
#	"Role": "home_page"
# }

# Website user home page (by function)
# get_website_user_home_page = "dana_erp.utils.get_home_page"

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# Installation
# ------------

# before_install = "dana_erp.install.before_install"
after_sync = "dana_erp.install.install_client_scripts"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "dana_erp.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# Document Events
# ---------------
# Hook on document methods and events

# doc_events = {
# 	"*": {
# 		"on_update": "method",
# 		"on_cancel": "method",
# 		"on_trash": "method"
#	}
# }

doc_events = {
        ("Sales Invoice", "Purchase Invoice", "Stock Entry"): {
                "validate": "dana_erp.sales_invoice.guard_review_draft",
                "before_submit": "dana_erp.sales_invoice.guard_review_draft",
                "on_trash": "dana_erp.sales_invoice.guard_review_draft",
                "before_discard": "dana_erp.sales_invoice.guard_review_draft",
                "before_cancel": "dana_erp.sales_invoice.guard_linked_cancellation",
        },
        "Sales Invoice": {
                "before_validate": "dana_erp.sales_invoice.prepare_batches",
                "validate": "dana_erp.sales_invoice.set_tax_in_words",
                "on_cancel": "dana_erp.sales_invoice.reverse_batches",
                "on_discard": "dana_erp.sales_invoice.reverse_batches",
                "on_trash": "dana_erp.sales_invoice.reverse_batches",
        },
        "Stock Entry": {
#                "before_insert": "dana_erp.validations.stock_entry_validation",
                "before_print": "dana_erp.batch_utils.set_stock_entry_print_batches",
                "before_submit": "dana_erp.validations.stock_entry_submit",
                "on_submit":"dana_erp.validations.stock_entry_consumption",
        },
        "Stock Reconciliation": {
                "on_submit":"dana_erp.validations.stock_reconciliation_submit"
        },
        "Salary Slip":{
                "validate":"dana_erp.validations.salary_slip_validation"
        },
        "Sales Order": {
                "validate": [
                        "dana_erp.validations.sales_order_validation",
                        "dana_erp.validations.sales_order_stamp_validation",
                ],
        },
}

doctype_list_js = {"Additional Salary":"public/js/additional_salary_list.js"}
# Scheduled Tasks
# ---------------

#scheduler_events = {
# 	"all": [
# 		"dana_erp.tasks.all"
# 	],
# 	"daily": [
# 		"dana_erp.tasks.daily"
# 	],
# 	"hourly": [
# 		"dana_erp.tasks.hourly"
# 	],

#    "*/45 * * * *": [
#       "dana_erp.tasks.set_overtime",
#    ],


# 	"weekly": [
# 		"dana_erp.tasks.weekly"
# 	]
# 	"monthly": [
# 		"dana_erp.tasks.monthly"
# 	]
#}

# Testing
# -------

# before_tests = "dana_erp.install.before_tests"

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "dana_erp.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "dana_erp.task.get_dashboard_data"
# }


@frappe.whitelist()
def mark_employee_attendance_custom(
    employee_list, status, date, leave_type=None, company=None,
    late_entry=None, early_exit=None, shift=None,
):
    if isinstance(employee_list, str):
        employee_list = json.loads(employee_list)

    for employee in employee_list:
        if isinstance(employee, str):
            employee = {"employee": employee}

        employee_id = employee["employee"]
        attendance = frappe.get_doc(
            doctype="Attendance",
            employee=employee_id,
            employee_name=employee.get("employee_name"),
            attendance_date=getdate(date),
            status=status,
            leave_type=leave_type if status == "On Leave" else None,
            company=company or frappe.db.get_value("Employee", employee_id, "company"),
            late_entry=late_entry,
            early_exit=early_exit,
            shift=shift,
        )
        attendance.insert()
        attendance.submit()


fixtures = [
        "Custom Field",
        {
            "doctype": "Client Script",
            "filters": [
                [
                    "name",
                    "not in",
                    [
                        "Stock Entry-Client",
                        "Sales Order-Client",
                        "Pick List-Client",
                        "Production Plan-Client",
                        "Issue-Form",
                        "Sales Invoice-Form",
                    ],
                ],
            ],
        },
        {
            "doctype": "Print Format",
            "filters": [
                [
                    "name",
                    "not in",
                    [
                        "Buyers PO Print format DSIL",
                        "DANA JOB CARD",
                        "Dana PI",
                        "Dana PI-2",
                        "Dana Quo-2",
                        "Delivery Note",
                        "Delivery Note- wo Batch id",
                        "Kiran DN 2K25 Final",
                        "Kiran TI 2k25 Final",
                        "PO without Reqd by Date",
                        "SALES CONTRACT - DSI - EXPORT",
                        "Stamp PI",
                        "TI 2k25",
                    ],
                ],
            ],
        },
        "Workflow",
        "Tax Rule",
        {"doctype": "Role", "filters": [["name", "=", "v3"]]},
        {
            "doctype": "Custom DocPerm",
            "filters": [["role", "=", "v3"], ["parent", "=", "Serial and Batch Bundle"]],
        },
]

jinja = {
    "methods": [
        "dana_erp.api.in_words_for_cheque",
        "dana_erp.api.amount_for_cheque",
        "dana_erp.batch_utils.get_row_batch_numbers",
        "dana_erp.batch_utils.get_row_batch_quantities",
        "dana_erp.batch_utils.get_row_serial_numbers",
    ]
}

required_apps = ["erpnext", "hrms"]
app_include_js = [
    "/assets/dana_erp/js/navbar_link.js",
    "/assets/dana_erp/js/finished_goods_stock.js",
]
on_login = "dana_erp.login_redirect.on_login"
role_home_page = {"v3": "stock_entry"}

# Keep commands used by existing Client Scripts and external clients valid.
_legacy_commands = {
    "dana.api": (
        "get_quantity_for_material_request",
        "get_open_count",
        "get_details_for_stock_entry_item",
        "save_stock_entry",
        "get_stock_entry_list",
        "get_item_details",
        "get_valid_batches",
        "get_valid_batches_of_item",
        "create_stock_entry_finish",
        "get_batch_details",
        "get_pick_list",
        "save_picklist",
        "get_dn_list",
        "save_delivery_note",
        "set_overtime_data",
        "generate_xl_timesheet",
        "set_task_link",
        "get_serial_no",
        "warehouse_check",
        "batch",
        "inter_company_sales_invoice_api",
        "login",
        "filter_fields",
        "link_field_data",
        "start_button_toggle_check",
        "finish_button_check",
        "check_quantity",
        "create_sales_order",
        "create_stock_entry",
        "auto_fetch_from_pi",
        "in_words_for_cheque",
        "amount_for_cheque",
    ),
    "dana.validations": (
        "number_in_words",
        "repack_validation",
    ),
    "dana.tasks": (
        "set_overtime",
    ),
    "dana.hooks": (
        "mark_employee_attendance_custom",
    ),
    "dana_group.stock": (
        "get_sales_person_by_sales_order",
        "get_batch_details",
        "update_batch_book_for_salesperson",
        "create_material_receipt",
        "get_warehouses",
        "create_material_issue",
        "create_material_issue_old",
    ),
}
override_whitelisted_methods = {
    f"{old_module}.{method}": f"dana_erp.{old_module.split('.')[1]}.{method}"
    for old_module, methods in _legacy_commands.items()
    for method in methods
}

override_whitelisted_methods.update({
    "erpnext.hr.doctype.employee_attendance_tool.employee_attendance_tool.mark_employee_attendance":
        "dana_erp.hooks.mark_employee_attendance_custom",
})
