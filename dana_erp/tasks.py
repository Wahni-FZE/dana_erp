import frappe
from frappe.utils.background_jobs import enqueue

@frappe.whitelist()
def set_overtime():
    enqueue("dana_erp.api.set_overtime_data")