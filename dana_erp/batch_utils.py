from collections import defaultdict
from html import escape

import frappe
from erpnext.stock.doctype.batch.batch import get_batch_qty
from erpnext.stock.doctype.serial_and_batch_bundle.serial_and_batch_bundle import (
    get_batch_qty_for_stock,
)
from erpnext.stock.serial_batch_bundle import get_serial_nos_from_bundle
from frappe.utils import flt


def get_batch_balances(*, batch_no=None, item_code=None):
    """Return physical balances for historical batches and v15 bundles."""
    return get_batch_qty(
        batch_no=batch_no,
        item_code=item_code,
        for_stock_levels=True,
        consider_negative_batches=True,
        ignore_reserved_stock=True,
    )


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def search_valid_batches(doctype, txt, searchfield, start, page_len, filters):
    filters = frappe.parse_json(filters)
    item_code = filters.get("item_code") if isinstance(filters, dict) else None
    if doctype != "Batch" or not item_code:
        return []

    batches = get_eligible_batches(item_code, txt=txt)
    return [(batch.name,) for batch in batches[start : start + page_len]]


def get_eligible_batches(item_code=None, *, txt=None):
    filters = {"disabled": 0, "batch_qty": (">", 0)}
    if item_code:
        if not isinstance(item_code, str):
            return []
        filters["item"] = item_code

    query_options = {}
    if txt is not None:
        filters["name"] = ("like", f"%{txt}%")
        query_options["order_by"] = "name asc"

    batches = frappe.get_list("Batch", filters=filters, **query_options)
    if not batches:
        return []

    balances = get_batch_qty_for_stock(
        batch_no=[batch.name for batch in batches],
        for_stock_levels=True,
        consider_negative_batches=True,
        ignore_reserved_stock=True,
    )
    if not balances:
        return []

    warehouses = set(
        frappe.get_list(
            "Warehouse",
            filters={"name": ("in", {row.warehouse for row in balances})},
            pluck="name",
            limit=0,
        )
    )
    quantities = defaultdict(int)
    for row in balances:
        if row.warehouse in warehouses:
            quantities[row.batch_no] += row.qty

    return [batch for batch in batches if quantities[batch.name] > 0]


def get_row_batch_quantities(row):
    bundle = row.get("serial_and_batch_bundle")
    row_qty = flt(row.get("qty"))
    if bundle:
        quantities = defaultdict(float)
        factor = flt(row.get("conversion_factor")) or 1
        sign = -1 if row_qty < 0 else 1
        for entry in frappe.get_all(
            "Serial and Batch Entry",
            filters={"parent": bundle, "batch_no": ("is", "set")},
            fields=["batch_no", "qty"],
            order_by="idx",
        ):
            quantities[entry.batch_no] += sign * abs(flt(entry.qty)) / factor
        if quantities:
            return dict(quantities)

    batch_no = row.get("batch_no")
    return {batch_no: row_qty} if batch_no else {}


def get_row_batch_numbers(row):
    return ", ".join(get_row_batch_quantities(row))


def set_stock_entry_print_batches(doc, method, settings=None):
    # Desk preview sends print_format, while printview and PDF use format.
    if (frappe.form_dict.get("format") or frappe.form_dict.get("print_format")) != "Stock Entry-DO":
        return

    bundles = {row.serial_and_batch_bundle for row in doc.items if row.serial_and_batch_bundle}
    if not bundles:
        return

    batches = defaultdict(dict)
    for entry in frappe.get_all(
        "Serial and Batch Entry",
        filters={"parent": ("in", list(bundles)), "batch_no": ("is", "set")},
        fields=["parent", "batch_no"],
        order_by="parent, idx",
    ):
        batches[entry.parent][entry.batch_no] = None

    # The classic layout hides the Batch No column if every row is empty.
    for row in doc.items:
        if numbers := batches.get(row.serial_and_batch_bundle):
            row.batch_no = escape(", ".join(numbers))


def get_row_serial_numbers(row):
    serial_no = row.get("serial_no")
    if serial_no:
        return serial_no
    return ", ".join(get_serial_nos_from_bundle(row.get("serial_and_batch_bundle")))
