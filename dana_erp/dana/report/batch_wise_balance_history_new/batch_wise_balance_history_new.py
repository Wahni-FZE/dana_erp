# Copyright (c) 2013, Fafadia Tech and contributors
# For license information, please see license.txt

import frappe
from erpnext.stock.report.batch_wise_balance_history.batch_wise_balance_history import (
	get_stock_ledger_entries,
)
from frappe import _
from frappe.utils import cint, flt, getdate


def execute(filters=None):
	filters = frappe._dict(filters or {})
	filters.item_code = filters.item_code or filters.item
	if not filters.from_date or not filters.to_date:
		frappe.throw(_("From Date and To Date are required"))

	filters.from_date = str(getdate(filters.from_date))
	filters.to_date = str(getdate(filters.to_date))
	if filters.from_date > filters.to_date:
		frappe.throw(_("From Date must be before To Date"))

	float_precision = cint(frappe.db.get_default("float_precision")) or 3

	columns = get_columns(filters)
	item_map = get_item_details(filters)
	iwb_map = get_item_warehouse_batch_map(filters, float_precision)

	data = []
	for item in sorted(iwb_map):
		if not filters.item_code or filters.item_code == item:
			for wh in sorted(iwb_map[item]):
				for batch in sorted(iwb_map[item][wh]):
					qty_dict = iwb_map[item][wh][batch]
					if qty_dict.opening_qty or qty_dict.in_qty or qty_dict.out_qty or qty_dict.bal_qty:
						data.append(
							[
								item,
								item_map[item]["item_name"],
								item_map[item]["description"],
								wh,
								batch,
								flt(qty_dict.opening_qty, float_precision),
								flt(qty_dict.in_qty, float_precision),
								flt(qty_dict.out_qty, float_precision),
								flt(qty_dict.bal_qty, float_precision),
								item_map[item]["stock_uom"],
							]
						)

	batch_column = 4
	batch_names = sorted({row[batch_column] for row in data if row[batch_column]})
	batch_details = {}
	if batch_names:
		batch_details = {
			batch.name: batch
			for batch in frappe.get_list(
				"Batch",
				filters={"name": ["in", batch_names]},
				fields=["name", "booked_for_salesperson", "batch_desc"],
				limit=len(batch_names),
			)
		}
	for row in data:
		batch = batch_details.get(row[batch_column], {})
		row[batch_column + 1 : batch_column + 1] = [
			batch.get("booked_for_salesperson"),
			batch.get("batch_desc"),
		]

	return columns, data


def get_columns(filters):
	return [
		_("Item") + ":Link/Item:100",
		_("Item Name") + "::150",
		_("Description") + "::150",
		_("Warehouse") + ":Link/Warehouse:100",
		_("Batch") + ":Link/Batch:100",
		{
			"fieldname": "booked_for_salesperson",
			"label": _("Booked For Salesperson"),
			"fieldtype": "Data",
			"width": 210,
		},
		{"fieldname": "batch_desc", "label": _("Batch Desc"), "fieldtype": "Data", "width": 150},
		_("Opening Qty") + ":Float:90",
		_("In Qty") + ":Float:80",
		_("Out Qty") + ":Float:80",
		_("Balance Qty") + ":Float:90",
		_("UOM") + "::90",
	]


def get_item_warehouse_batch_map(filters, float_precision):
	sle = get_stock_ledger_entries(filters)
	iwb_map = {}

	from_date = getdate(filters["from_date"])
	to_date = getdate(filters["to_date"])

	for d in sle:
		iwb_map.setdefault(d.item_code, {}).setdefault(d.warehouse, {})\
			.setdefault(d.batch_no, frappe._dict({
				"opening_qty": 0.0, "in_qty": 0.0, "out_qty": 0.0, "bal_qty": 0.0
			}))
		qty_dict = iwb_map[d.item_code][d.warehouse][d.batch_no]
		if d.posting_date < from_date:
			qty_dict.opening_qty = flt(qty_dict.opening_qty, float_precision) \
				+ flt(d.actual_qty, float_precision)
		elif d.posting_date >= from_date and d.posting_date <= to_date:
			if flt(d.actual_qty) > 0:
				qty_dict.in_qty = flt(qty_dict.in_qty, float_precision) + flt(d.actual_qty, float_precision)
			else:
				qty_dict.out_qty = flt(qty_dict.out_qty, float_precision) \
					+ abs(flt(d.actual_qty, float_precision))

		qty_dict.bal_qty = flt(qty_dict.bal_qty, float_precision) + flt(d.actual_qty, float_precision)

	return iwb_map


def get_item_details(filters):
	item_map = {}
	for d in frappe.db.sql("select name, item_name, description, stock_uom from tabItem", as_dict=1):
		item_map.setdefault(d.name, d)

	return item_map
