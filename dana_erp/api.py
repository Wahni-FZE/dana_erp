import json
from io import BytesIO
import frappe
from frappe import _
from frappe import auth

import pandas as pd
from dateutil import parser
from calendar import monthrange
from datetime import datetime
from frappe.utils import now
from frappe.utils import get_link_to_form
from six.moves import map
from dana_erp.batch_utils import get_batch_balances
from erpnext.accounts.doctype.sales_invoice.sales_invoice import make_inter_company_purchase_invoice
from erpnext.manufacturing.doctype.work_order.work_order import make_stock_entry
from frappe.model.mapper import get_mapped_doc
from num2words import num2words

@frappe.whitelist()
def get_quantity_for_material_request(so_id):
    total_quantity = []
    final_data = []
    doc = frappe.get_doc("Sales Order", so_id)
    for item in doc.raw_materials_table:
        d = {}
        d["item_code"] = item.item_code
        d["qty"] = item.qty
        total_quantity.append(d)
    all = frappe.get_all("Stock Entry", {"sales_order":so_id, "docstatus":1})
    for se in all:
        se_doc = frappe.get_doc("Stock Entry", se.name)
        for se_item in se_doc.items:
            for so_item in total_quantity:
                if se_item.item_code == so_item["item_code"]:
                   so_item["qty"] = so_item["qty"] - se_item.qty
    for item in total_quantity:
        if item["qty"] > 0:
           final_data.append(item)
    return final_data

@frappe.whitelist()
def get_open_count(so_id, doctype, filter_doctype):
    out = []
    total = len(frappe.get_all(doctype, fields='name', filters={filter_doctype: so_id}))
    out.append({'no': total})
    out = {
        'count': out,
    }
    return out

@frappe.whitelist()
def get_details_for_stock_entry_item(pp_items):
    all_data = []
    pp_items = json.loads(pp_items)
    for item in pp_items:
        if item["actual_qty"] >= item["quantity"]:
            single_data = {}
            single_data["item_code"] = item["item_code"]
            single_data["qty"] = item["quantity"]
            single_data["uom"] = item["uom"]
            all_data.append(single_data)
    return all_data

@frappe.whitelist()
def save_stock_entry(**kwargs):
    action = kwargs["action"]
    data = kwargs["data"]
    doc = frappe.get_doc("Stock Entry", data["name"])
    if action == "submit":
        doc.submit()
        frappe.db.commit()
        return True

    doc.items = []
    doc.set_posting_time = 1
    doc.posting_date = data["posting_date"]
    doc.posting_time = data["posting_time"]
    doc.from_warehouse = data["from_warehouse"] if "from_warehouse" in data else ""
    doc.to_warehouse = data["to_warehouse"] if "to_warehouse" in data else ""
    for item in data["items"]:
        batch_no =  item["batch_no"] if "batch_no" in item.keys() else ""
        s_warehouse =  item["s_warehouse"] if "s_warehouse" in item.keys() else ""
        t_warehouse =  item["t_warehouse"] if "t_warehouse" in item.keys() else ""
        doc.append("items",{"item_code":item["item_code"],
                   "s_warehouse":s_warehouse,
                   "t_warehouse":t_warehouse, "qty":item["qty"],
                   "batch_no":batch_no})
    doc.save()
    frappe.db.commit()

@frappe.whitelist()
def get_stock_entry_list(work_order=None, stock_entry=None):
    if not work_order and not stock_entry:
        frappe.response["data"] = frappe.get_all("Stock Entry", fields=["name", "docstatus", "modified", "stock_entry_type"], order_by="modified desc")

    if work_order and not stock_entry:
        frappe.response["data"] = frappe.get_list(
            "Stock Entry", filters={"work_order": work_order},
            fields=["name", "docstatus", "modified", "stock_entry_type"], order_by="modified desc",
        )

    if stock_entry and not work_order:
        frappe.response["data"] = frappe.get_list("Stock Entry", filters={"name" :  ["in", stock_entry]}, fields=["name", "docstatus", "modified","stock_entry_type"], order_by="modified desc")

    return []

@frappe.whitelist()
def get_item_details(item_code):
    item = frappe.get_value("Item", item_code, ["item_name", "item_group", "description"], as_dict=True)
    if item is not None:
        item.rate = frappe.get_value(
            "Item Price", {"item_code": item_code}, "price_list_rate", order_by="modified desc"
        ) or 0
    return item

@frappe.whitelist()
def get_valid_batches():
    valid_batch_list = []
    all_batches = frappe.get_list("Batch",{"disabled":0,"batch_qty":[">",0]})
    for batch in all_batches:
        qty = 0
        warehouse_values = get_batch_balances(batch_no=batch.name)
        for warehouse in warehouse_values:
            qty += warehouse["qty"]
        if qty > 0:
            valid_batch_list.append(batch.name)
    return valid_batch_list

@frappe.whitelist()
def get_valid_batches_of_item(item_code=None):
    valid_batch_list = [{"name":""}]
    all_batches = frappe.get_list("Batch",{"disabled":0,"batch_qty":[">",0]})
    for batch in all_batches:
        qty = 0
        if item_code and item_code != frappe.get_value("Batch", batch.name, "item"):
            continue
        warehouse_values = get_batch_balances(batch_no=batch.name)
        for warehouse in warehouse_values:
            qty += warehouse["qty"]
        if qty > 0:
            valid_batch_list.append(batch)
    return valid_batch_list

@frappe.whitelist()
def create_stock_entry_finish(work_order):
    qty = frappe.get_value("Work Order", work_order, "qty")
    se_dict = make_stock_entry(work_order, "Manufacture", qty)
    se_doc = frappe.get_doc(se_dict)
    se_doc.insert()
    se_doc.save()
    frappe.db.commit()
    return se_doc.name

@frappe.whitelist()
def get_batch_details(batch):
    batch_qty = get_batch_balances(batch_no=batch)
    batch_details = frappe.get_value("Batch",batch,["item","item_name","batch_qty","stock_uom","manufacturing_date","expiry_date","batch_desc","booked_on","booked_for_salesperson"],as_dict=1)
    return {"batch_qty":batch_qty,"batch_details":batch_details}

@frappe.whitelist()
def get_pick_list():
    return frappe.get_all("Pick List", filters={"docstatus":0},fields=["name", "docstatus", "modified"], order_by="modified desc")

@frappe.whitelist()
def save_picklist(**kwargs):
    pick_list_doc = frappe.get_doc("Pick List", kwargs["pick_list_id"])
    for location in pick_list_doc.locations:
        for item in json.loads(kwargs["items"]):
            if item["name"] == location.name:
                location.batch_no = item["batch_no"]
    pick_list_doc.save()
    frappe.db.commit()

@frappe.whitelist()
def get_dn_list():
    return frappe.get_all("Delivery Note", fields=["name", "docstatus", "modified","customer","status"], order_by="modified desc")


@frappe.whitelist()
def save_delivery_note(**kwargs):
    action = kwargs["action"]
    data = kwargs["data"]
    doc = frappe.get_doc("Delivery Note", data["name"])
    if action == "submit":
        doc.submit()
        frappe.db.commit()
        return True

    doc.items = []
    doc.set_posting_time = 1
    doc.posting_date = data["posting_date"]
    doc.posting_time = data["posting_time"]
    if "set_target_warehouse" in data:
        doc.set_target_warehouse = data["set_target_warehouse"]
    if "set_warehouse" in data:
        doc.set_warehouse = data["set_warehouse"]
    for item in data["items"]:
        batch_no =  item["batch_no"] if "batch_no" in item.keys() else ""
        s_warehouse =  item["warehouse"] if "warehouse" in item.keys() else ""
        t_warehouse =  item["target_warehouse"] if "target_warehouse" in item.keys() else ""
        doc.append("items",{"item_code":item["item_code"],
                   "warehouse":s_warehouse,
                   "target_warehouse":t_warehouse, "qty":item["qty"],
                   "batch_no":batch_no})
    try:
        doc.save()
        frappe.db.commit()
    except Exception as e:
        print(e)

def get_dates():
    now=datetime.now()
    month=int(now.strftime("%m"))
    year=int(now.strftime("%Y"))
    if month==1:
        month=12
        year=year-1
    else:
        month=month-1
    no_days = monthrange(year,month)[1]
    from_date = datetime(year,month,1)
    to_date = datetime(year,month,no_days,23,59)
    return from_date,to_date

def calculate_overtime_salary(from_date,to_date,name):
    overtime_hours = frappe.db.sql(f"SELECT sum(hours) from `tabTimesheet Detail` WHERE from_time BETWEEN '{from_date}' AND '{to_date}' AND parent IN(SELECT name FROM `tabTimesheet` WHERE docstatus=1 AND employee=(%s))",name)[0][0]
    doc = frappe.get_doc('Employee',name)
    overtime_charge = doc.overtime_charges
    if not overtime_hours:
        overtime_salary = 0 
    else:
        overtime_salary = overtime_hours*overtime_charge
    return overtime_salary,overtime_hours,overtime_charge

@frappe.whitelist()
def set_overtime_data():
    from_date,to_date = get_dates()
    for employee in frappe.get_all("Employee"):
        name=employee["name"]
        comp=frappe.get_doc("Employee",name)
        company=comp.company
        overtime_salary,overtime_hours,overtime_charge = calculate_overtime_salary(from_date,to_date,name)
        print(overtime_salary)
        if overtime_salary != 0:
            doc = frappe.new_doc('Additional Salary')
            doc.employee = employee["name"]
            doc.salary_component = "Overtime Salary"
            doc.overtime_hours = overtime_hours
            doc.overtime_charges = overtime_charge
            doc.amount = overtime_salary
            doc.company = company
            doc.payroll_date = from_date
            doc.insert()
            doc.save()
            doc.submit()
            frappe.db.commit()

@frappe.whitelist()
def generate_xl_timesheet(branch):
    all_data=[]
    employees = frappe.get_all('Employee',{'branch':branch})
    for employee in employees:
        doc = frappe.get_doc('Employee',employee["name"])
        df = pd.DataFrame()
        all_data.append(["","TS-.YYYY.-",doc.company,doc.name,doc.employee_name,"","Execution",datetime.now(),"",""])
    df = pd.DataFrame(all_data, columns=['ID','Series','Company','Employee','Employee Name','ID (Time Sheets)','Activity Type (Time Sheets)','From Time (Time Sheets)','To Time (Time Sheets)','Hrs (Time Sheets)'])
    workbook = BytesIO()
    df.to_excel(workbook, index=False)
    frappe.local.response.filename = f"{branch}.xlsx"
    frappe.local.response.filecontent = workbook.getvalue()
    frappe.local.response.type = "download"

@frappe.whitelist()
def set_task_link(name):
    all = frappe.get_all("Task",{"issue":name})
    task=[]
    for i in all:
        task.append(i["name"])
    form_links = list(map(lambda d: frappe.utils.get_link_to_form('Task', d), task))
    if len(form_links) > 0:
        message = _("The following tasks were created: <br><br> {0}").format(form_links)
        frappe.msgprint(message)

@frappe.whitelist()
def get_serial_no(serial_no):
    serial_details = frappe.get_doc("Serial No",serial_no)
    item = frappe.get_doc("Item",serial_details.item_code)
    row={}
    row["item_code"] = serial_details.item_code
    row["qty"] = 1
    row["uom"] = item.stock_uom
    row["status"] = serial_details.status
    if serial_details.dana_serial_no:
        row["dana_serial_no"] = serial_details.dana_serial_no
    else:
        row["dana_serial_no"] = ""
    if serial_details.warehouse:
        row["warehouse"] = serial_details.warehouse
    else:
        row["warehouse"] = ""
    row["conversion_factor"] = 1
    return {"serial_details":row}

@frappe.whitelist()
def warehouse_check(batch_no,stock_entry,warehouse):
    batch_qty = get_batch_balances(batch_no=batch_no)
    for i in batch_qty:
        if (i["qty"]>0):
            bq = i["qty"]
            warehouse = i["warehouse"]
    stock_doc = frappe.get_doc("Stock Entry",stock_entry)
    from_warehouse = stock_doc.from_warehouse
    if (warehouse == from_warehouse):
        return {"fw":from_warehouse,"w":warehouse,"flag":"yes"}
    else:
        return  {"fw":from_warehouse,"w":warehouse,"flag":"no"}

@frappe.whitelist()
def batch(batch_no,stock_entry,warehouse):
    batch_details = frappe.get_doc("Batch",batch_no)
    item = frappe.get_doc("Item",batch_details.item)
    stock_doc = frappe.get_doc("Stock Entry",stock_entry)
    work_order = frappe.get_doc("Work Order",stock_doc.work_order)
    warehouse = warehouse or stock_doc.from_warehouse
    balances = get_batch_balances(batch_no=batch_no)
    balance = next(
        (
            row for row in reversed(balances)
            if row["qty"] > 0 and (not warehouse or row["warehouse"] == warehouse)
        ),
        None,
    )
    if not balance:
        frappe.throw(_("Batch {0} has no available stock in the requested warehouse").format(batch_no))

    required = [row for row in work_order.required_items if row.item_code == item.name]
    if not required:
        frappe.throw(_("Item {0} is not required by this Work Order").format(item.name))
    pending = sum(max(row.required_qty - row.transferred_qty, 0) for row in required)

    return {"batch_details": {
        "item_code": item.name,
        "qty": min(balance["qty"], pending),
        "uom": item.stock_uom,
        "warehouse": balance["warehouse"],
        "conversion_factor": 1,
    }}

@frappe.whitelist(methods=["POST"])
def inter_company_sales_invoice_api(batch_no,ic_target_warehouse):
    date_time = parser.parse(now())
    batch_qty = get_batch_balances(batch_no=batch_no)
    balance = next((row for row in reversed(batch_qty) if row["qty"] > 0), None)
    if not balance:
        frappe.throw(_("Batch {0} has no available stock").format(batch_no))
    batch_warehouse = balance["warehouse"]
    source_warehouse = frappe.get_doc('Warehouse',batch_warehouse)
    warehouse = frappe.get_doc('Warehouse',ic_target_warehouse)
    target_company = frappe.get_doc('Company',warehouse.company)
    company = frappe.get_doc('Company',source_warehouse.company)
    if company.name == target_company.name:
        frappe.throw(_("Inter Company Transfer not allowed within same company, use Move Button"))

    customer_name = frappe.db.get_value(
        "Customer", {"represents_company": target_company.name}, "name", order_by="modified desc"
    )
    if not customer_name:
        frappe.throw(_("No internal customer represents {0}").format(target_company.name))
    customer = frappe.get_doc("Customer", customer_name)
    selling = frappe.get_doc("Selling Settings")
    cost_center = company.cost_center
    batch_doc = frappe.get_doc('Batch',batch_no)
    items=[]
    row={}
    row["item_code"] = batch_doc.item
    item = frappe.get_doc('Item',batch_doc.item)
    row["qty"] = balance["qty"]
    row["uom"] = item.stock_uom
    row["rate"] = item.valuation_rate 
    row["warehouse"] = batch_warehouse
    row["batch_no"] = batch_no
    row["use_serial_batch_fields"] = 1
    row["cost_center"] = cost_center
    items.append(row)
    invoice_doc = frappe.get_doc({"doctype":"Sales Invoice",
                          "company":company.name,
                          "set_posting_time":1,
                          "posting_date":date_time.date(),
                          "posting_time":date_time.time(),
                          "due_date":date_time.date(),
                          "items":items,
                          "customer":customer.name,
                          "is_internal_customer": 1,
                          "represents_company": customer.represents_company,
                          "selling_price_list":selling.selling_price_list,
                          "currency":"AED",
                          "set_warehouse":batch_warehouse,
                          "update_stock": 1,
                          "ic_target_warehouse": ic_target_warehouse,
                         })
    invoice_doc.insert()
    invoice_doc.save()
    invoice_doc.submit()
    create_purchase_invoice(invoice_doc.name)
    return {"name": invoice_doc.name}

def create_purchase_invoice(si_name):
    pi_doc = make_inter_company_purchase_invoice(si_name, target_doc=None)
    si_doc =frappe.get_doc("Sales Invoice",si_name)
    pi_doc.set_warehouse = si_doc.ic_target_warehouse
    for row in pi_doc.items:
        row.warehouse = si_doc.ic_target_warehouse
        if row.batch_no and not row.serial_and_batch_bundle:
            row.use_serial_batch_fields = 1
    pi_doc.insert()
    pi_doc.submit()

       
@frappe.whitelist( allow_guest=True )
def login(usr, pwd):
    try:
        login_manager = frappe.auth.LoginManager()
        login_manager.authenticate(user=usr, pwd=pwd)
        login_manager.post_login()
    except frappe.exceptions.AuthenticationError:
        frappe.clear_messages()
        frappe.local.response["message"] = {
            "success_key":0,
            "message":"Authentication Error!"
        }

        return

    api_generate = generate_keys(frappe.session.user)
    user = frappe.get_doc('User', frappe.session.user)

    frappe.response["message"] = {
        "success_key":1,
        "message":"Authentication success",
        "sid":frappe.session.sid,
        "api_key":user.api_key,
        "api_secret":api_generate,
        "username":user.username,
        "email":user.email
    }



def generate_keys(user):
    user_details = frappe.get_doc('User', user)
    api_secret = frappe.generate_hash(length=15)

    if not user_details.api_key:
        api_key = frappe.generate_hash(length=15)
        user_details.api_key = api_key

    user_details.api_secret = api_secret
    user_details.save()

    return api_secret

@frappe.whitelist( allow_guest=True )
def filter_fields(doctype):
    doc = frappe.get_doc("Mobile App Filters")
    fields =  []
    for i in doc.get("app_filter_table"):
        if doctype == "Work Order":
            if i.document == "Work Order":
                row = {}
                row["label"]=i.field_name
                row["name"] = i.filter_fields_label
                row["fieldtype"] = i.filter_field_type
                row["doc"] = i.filter_field_doctype
                fields.append(row)
        if doctype == "Stock Entry":
            if i.document == "Stock Entry":
                row = {}
                row["label"]=i.field_name
                row["name"] = i.filter_fields_label
                row["fieldtype"] = i.filter_field_type
                row["doc"] = i.filter_field_doctype
                fields.append(row)
        if doctype == "Delivery Note":
            if i.document == "Delivery Note":
                row = {}
                row["label"]=i.field_name
                row["name"] = i.filter_fields_label
                row["fieldtype"] = i.filter_field_type
                row["doc"] = i.filter_field_doctype
                fields.append(row)
    return fields

@frappe.whitelist()
def link_field_data(doctype):
    return frappe.get_list(doctype, fields=["name"], limit_page_length=0, order_by="modified desc")
#code for start button and finish button

@frappe.whitelist( allow_guest=True )
def start_button_toggle_check(doc_name):
    doc = frappe.get_doc("Work Order",doc_name)
    purpose = "Material Transfer for Manufacture"
    max =  0
    if doc.skip_transfer:
        max = float(doc.qty) - float(doc.produced_qty)
    else:
        if purpose == "Manufacture":
            max = float(doc.material_transferred_for_manufacturing) - float(doc.produced_qty)
        else:
            max = float(doc.qty) - float(doc.material_transferred_for_manufacturing)    
    if (doc.skip_transfer == 1 or doc.transfer_material_against == 'Job Card'):
        return {"flag":"false"}
    elif(doc.material_transferred_for_manufacturing < doc.qty and doc.status != 'Stopped'):
        return {"flag":"true","max":str(max)}
    else:
        return {"flag":"false"}   

@frappe.whitelist( allow_guest=True )
def finish_button_check(doc_name):
    purpose = "Manufacture"
    doc = frappe.get_doc("Work Order",doc_name)
    max =  0
    if doc.skip_transfer:
        max = float(doc.qty) - float(doc.produced_qty)
    else:
        if purpose == "Manufacture":
            max = float(doc.material_transferred_for_manufacturing) - float(doc.produced_qty)
        else:
            max = float(doc.qty) - float(doc.material_transferred_for_manufacturing) 
    if doc.skip_transfer == 0:
        if ((float(doc.produced_qty) < float(doc.material_transferred_for_manufacturing)) and doc.status != 'Stopped'):
            return {"flag":"true","max":str(max)}
        else:
            return {"flag":"false"}
    elif float(doc.produced_qty) < float(doc.qty) and doc.status != "Stopped":
        return {"flag":"true","max":str(max)}
    else:
        return {"flag":"false"}

@frappe.whitelist( allow_guest=True )
def check_quantity(doc_name,purpose,quantity):
    try:
        doc = frappe.get_doc("Work Order",doc_name)
        max =  0
        if doc.skip_transfer:
            max = float(doc.qty) - float(doc.produced_qty)
        else:
            if purpose == "Manufacture":
                max = float(doc.material_transferred_for_manufacturing) - float(doc.produced_qty)
            else:
                max = float(doc.qty) - float(doc.material_transferred_for_manufacturing)
        #max = max + (doc.qty * (doc.__onload.overproduction_percentage or 0.0)) / 100;
        if float(quantity) > max:
            return "Quantity must not be more than " + str(max)            
        else:
            se_dict = make_stock_entry(doc.name,purpose,quantity)
            se_doc = frappe.get_doc(se_dict)
            se_doc.insert()
            se_doc.save()
            frappe.db.commit()      
            return str(se_doc.name) + " Created Successfully"
    except Exception as e:
        return str(e)

@frappe.whitelist()
def create_sales_order(source_name):
    target_doc = None
    ignore_permissions = True
    doclist = get_mapped_doc(
		"Sales Order",
		source_name,
		{
			"Sales Order": {
				"doctype": "Dana Job Card",
				"field_map": {
					"name": "sales_order",
				},
				"field_no_map": ["disabled"],
			}
		},
		target_doc,
		ignore_permissions=ignore_permissions,
	)
    return doclist

@frappe.whitelist()
def create_stock_entry(source_name):
    target_doc = None
    ignore_permissions = True
    doclist = get_mapped_doc(
		"Dana Job Card",
		source_name,
		{
			"Dana Job Card": {
				"doctype": "Stock Entry",
				"field_map": {
					"name": "dana_job_card",
				},
				"field_no_map": ["disabled"],
			}
		},
		target_doc,
		ignore_permissions=ignore_permissions,
	)
    return doclist

def repack(kwargs):
    batch_doc = frappe.new_doc("Batch")
    b_id = kwargs['batch_id']
    batch_doc.batch_id = b_id
    batch_doc.item = kwargs['to_item']
    batch_doc.batch_desc = frappe.get_value("Batch",kwargs['doc_name'],"batch_desc")
    batch_doc.save()
    se_doc = frappe.new_doc("Stock Entry")
    se_doc.company = frappe.get_value("Warehouse",kwargs['warehouse'],"company")
    se_doc.stock_entry_type = "Repack"
    se_doc.sales_order_number = kwargs['description']
    s_item = {
        "batch_no":kwargs['doc_name'],
        "use_serial_batch_fields": 1,
        "s_warehouse": kwargs['warehouse'],
        "item_code":kwargs['from_item'],
        "qty":kwargs['old_qty'],
        "uom":kwargs['uom']
    }
    t_item = {
        "batch_no":batch_doc.name,
        "use_serial_batch_fields": 1,
        "t_warehouse": kwargs['warehouse'],
        "item_code":kwargs['to_item'],
        "qty":kwargs['new_qty'],
        "uom":kwargs['uom']
    }
    se_doc.append("items",s_item)
    se_doc.append("items",t_item)
    se_doc.save()
    se_doc.submit()

@frappe.whitelist()
def auto_fetch_from_pi(**kwargs):
    so_doc = frappe.get_doc("Sales Order",kwargs["sales_order"])
    jc_table = []
    if kwargs["jc_type"] == "Lubricant":
        for i in so_doc.items:
            row = {
                "item":i.item_name,
                "qty":i.qty,
                "uom":i.uom   
            }
            jc_table.append(row)
    elif kwargs["jc_type"] == "Coil to Coil":
        for i in so_doc.items:
            row = {
                "item":i.item_name,
                "description":i.description,
                "qty":i.qty,
                "uom":i.uom   
            }
            jc_table.append(row)
    elif kwargs["jc_type"] in ["Fencing","Water Cooler and Chiller","Others"]:
        for i in so_doc.items:
            row = {
                "description":i.description,
                "qty":i.qty,
                "uom":i.uom   
            }
            jc_table.append(row)
    return jc_table

@frappe.whitelist()
def in_words_for_cheque(amount):
    words = num2words(amount)
    words = words.title()
    words = words.replace(" And "," ")
    words = words.replace(",","")
    if "Point" in words:
        words = words.replace("Point","And")
        words = words + " FILLS Only"
    else:
        words = words + " Only"
    return words

@frappe.whitelist()
def amount_for_cheque(amount):
    amount = amount.replace("AED ","")
    return amount
