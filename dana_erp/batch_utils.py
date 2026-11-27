from collections import defaultdict

import frappe
from frappe.utils import flt

from erpnext.stock.doctype.batch.batch import get_batch_qty
from erpnext.stock.serial_batch_bundle import get_serial_nos_from_bundle


def get_batch_balances(*, batch_no=None, item_code=None):
    """Return physical balances for historical batches and v15 bundles."""
    return get_batch_qty(
        batch_no=batch_no,
        item_code=item_code,
        for_stock_levels=True,
        consider_negative_batches=True,
        ignore_reserved_stock=True,
    )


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


def get_row_serial_numbers(row):
    serial_no = row.get("serial_no")
    if serial_no:
        return serial_no
    return ", ".join(get_serial_nos_from_bundle(row.get("serial_and_batch_bundle")))
