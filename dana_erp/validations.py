import frappe
from frappe.utils import flt, money_in_words

from dana_erp.api import repack

def stock_entry_validation(doc, method):
    if doc.stock_entry_type == "Manufacture":
        name = frappe.get_value("Stock Entry", {"stock_entry_type":"Material Transfer for Manufacture", "work_order":doc.work_order, "docstatus":1}, "name")
        if not name:
            return True

        items = []
        for item in doc.items:
            if item.t_warehouse:
                items.append(item)
        doc.items = []
        se_doc_mt = frappe.get_doc("Stock Entry", name)
        for se_item in se_doc_mt.items:
            doc.append("items",{"s_warehouse":doc.from_warehouse,
                          "item_code":se_item.item_code,
                          "item_group":se_item.item_group,
                          "qty":se_item.qty,
                          "uom":se_item.uom,
                          "conversion_factor":se_item.conversion_factor,
                          "stock_uom":se_item.stock_uom,
                          "transfer_qty":se_item.transfer_qty,
                          "batch_no":se_item.batch_no})
        for pr_item in items:
            doc.append("items", pr_item)

def stock_entry_submit(doc, method):
    if doc.rm_booking:
        for item in doc.items:
            if item.batch_no:
                item.booked_for = frappe.get_value("Batch", item.batch_no, "booked_for_salesperson")
                item.booked_on = frappe.get_value("Batch", item.batch_no, "booked_on")
                item.batch_desc = frappe.get_value("Batch", item.batch_no, "batch_desc")
                
def stock_reconciliation_submit(doc, method):
    for item in doc.items:
        if item.batch_no:
            batch_item_code = frappe.get_value("Batch", item.batch_no, "item")
            if item.item_code != batch_item_code:
                frappe.throw(f"Item Code - {item.item_code} does not match with Batch item code")
                return False

def stock_entry_consumption(doc,method):
    if doc.stock_entry_type == "Manufacture" and doc.work_order:
        work_order=doc.work_order
        work_order_doc = frappe.get_doc('Work Order',work_order)
        required_items=[]
        for item in work_order_doc.required_items:
            temp={}
            temp["item"]=item.item_code
            temp["qty"]=item.required_qty
            required_items.append(temp)
        xitems=[]
        for item in doc.items:
            if item.s_warehouse:
                temp2={}
                temp2["item"]=item.item_code
                temp2["qty"]=item.qty
                temp2["uom"]=item.uom
                xitems.append(temp2)
    
        message=""

        for i in range(len(xitems)):
            try:
                dic=xitems[i]
                dic1=required_items[i]
                if dic["item"]==dic1["item"]:
                    value = dic["qty"]-dic1["qty"]
                    if value>0:
                        message=message + dic["item"] + " is overconsumed by" + str(value) + " " + dic["uom"] + "\n"
                    if value<0:
                        message=message + dic["item"] + " is underconsumed by" + str(value) + " " + dic["uom"] + "\n"    
                    print(message)
            except Exception as e:
                print(e)
                continue
        frappe.msgprint(
            msg=message,
            title='Details',
        )
    
def sales_order_validation(doc, method):
    balance = flt(doc.d_balance_to_be_paid)
    doc.balance_in_words = money_in_words(balance, doc.currency) if balance else ""

def salary_slip_validation(doc, method):
    employee_filter = {"employee": doc.employee}
    additional_salary = frappe.db.get_value(
        "Additional Salary",
        employee_filter,
        ["overtime_hours", "overtime_charges"],
        as_dict=True,
        order_by="modified desc",
    )
    if additional_salary:
        for row in doc.get("earnings"):
            if row.salary_component == "Overtime Salary":
                row.description = (
                    f"Overtime Hours = {additional_salary.overtime_hours}"
                    f" Overtime Charges = {additional_salary.overtime_charges}"
                )

    base = frappe.db.get_value(
        "Salary Structure Assignment", employee_filter, "base", order_by="modified desc"
    )
    if base is not None:
        doc.monthly_base_pay = base / 12

def sales_order_stamp_validation(doc, method):
    if not doc.sales_person or not frappe.db.exists("SalesPerson Stamp Mapping", doc.sales_person):
        return

    stamp_doc = frappe.get_doc("SalesPerson Stamp Mapping", doc.sales_person)
    for row in stamp_doc.salesperson_company_stamp:
        if row.company == doc.company:
            doc.stamp_path = row.stamp_path

@frappe.whitelist()            
def number_in_words(**kwargs):
    string = money_in_words(kwargs['num'])
    return string

@frappe.whitelist(methods=["POST"])
def repack_validation(**kwargs):
    if frappe.db.exists("Batch",kwargs['batch_id']):
        if_exist = 1
        return if_exist
    else:
        if_exist = 0
        repack(kwargs)
        return if_exist
        

