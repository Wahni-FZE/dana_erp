import frappe

def on_login(login_manager):
    if "v3" in frappe.get_roles(login_manager.user):
        frappe.flags.home_page = "/stock_entry"
