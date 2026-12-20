"""Batch selection and stock documents owned by Sales Invoice rows."""

import json
from decimal import Decimal
from html import escape
from urllib.parse import urlsplit
from uuid import uuid4

import frappe
from frappe import _
from frappe.utils import flt, fmt_money, get_time, get_url_to_form, getdate, money_in_words, now_datetime

from erpnext.accounts.doctype.sales_invoice.sales_invoice import (
    get_inter_company_details,
    validate_inter_company_transaction,
)
from erpnext.stock.doctype.batch.batch import get_batch_qty
from erpnext.stock.get_item_details import get_conversion_factor


def set_tax_in_words(doc, method=None):
    doc.total_tax_in_words = money_in_words(doc.total_taxes_and_charges)


def _matching_items(item_code, source=None):
    item = frappe.get_doc("Item", item_code)
    item.check_permission("read")
    if item.disabled or not item.has_batch_no or item.has_serial_no:
        frappe.throw(_("Select an active, batch-tracked item without serial numbers."))

    filters = {
        "disabled": 0, "has_batch_no": 1, "has_serial_no": 0,
        "item_group": item.item_group, "stock_uom": item.stock_uom,
    }
    # Missing dimensions must not turn unrelated items into substitutes.
    if item.width and item.thk:
        thickness = Decimal(str(item.thk))
        tolerance = Decimal("0.05")
        filters.update(width=item.width, thk=("between", [thickness - tolerance, thickness + tolerance]))
        if source:
            filters["name"] = source
    elif source and source != item.name:
        return []
    else:
        filters["name"] = item.name

    return frappe.get_list("Item", filters=filters, pluck="name", limit=0)


@frappe.whitelist()
def get_batch_no_and_qty(item_code: str):
    """Available stock in stock UOM, including pre-bundle ledger entries."""
    if not frappe.has_permission("Sales Invoice", "create"):
        frappe.has_permission("Sales Invoice", "write", throw=True)

    balances = []
    for code in _matching_items(item_code):
        # Reservations are evaluated per item. Do not use the physical stock report here.
        for row in get_batch_qty(item_code=code):
            if row.qty > 0:
                balances.append(frappe._dict(
                    item_code=code, batch_no=row.batch_no, warehouse=row.warehouse, qty=row.qty
                ))
    if not balances:
        return []

    batches = dict(frappe.get_list(
        "Batch", filters={"name": ("in", {r.batch_no for r in balances}), "disabled": 0},
        fields=["name", "item"], as_list=True, limit=0,
    ))
    warehouses = dict(frappe.get_list(
        "Warehouse", filters={
            "name": ("in", {r.warehouse for r in balances}), "disabled": 0, "is_group": 0,
        },
        fields=["name", "company"], as_list=True, limit=0,
    ))
    result = []
    for row in balances:
        if batches.get(row.batch_no) == row.item_code and row.warehouse in warehouses:
            row.company = warehouses[row.warehouse]
            result.append(row)
    return sorted(result, key=lambda row: (row.warehouse, row.batch_no))


def _warehouse_company(name):
    if not isinstance(name, str) or not name:
        frappe.throw(_("Select a warehouse before choosing batches."))
    warehouse = frappe.get_doc("Warehouse", name)
    warehouse.check_permission("read")
    if warehouse.disabled or warehouse.is_group:
        frappe.throw(_("Select an active, non-group warehouse."))
    return warehouse.company


def _posting(doc):
    if doc.set_posting_time and doc.posting_date and doc.posting_time:
        date, time = doc.posting_date, doc.posting_time
    else:
        now = now_datetime()
        date, time = now.date(), now.time()
    return {
        "posting_date": getdate(date).isoformat(),
        "posting_time": get_time(time).isoformat(),
        "set_posting_time": 1,
    }


def _repack(doc, row, source, warehouse, company, qty, posting):
    # The source Batch is already locked for the duration of this save.
    name = source.batch_id + "R"
    while frappe.db.exists("Batch", name):
        name += "R"

    batch = frappe.new_doc("Batch")
    batch.flags.company = company
    batch.update({
        "batch_id": name, "item": row.item_code, "batch_desc": source.batch_desc,
        "ref_unique_id": doc.self_unique_id,
    })
    batch.insert()

    entry = frappe.new_doc("Stock Entry")
    entry.update({
        "company": company, "stock_entry_type": "Repack", "purpose": "Repack",
        "sales_order_number": row.sales_order, "ref_unique_id": doc.self_unique_id, **posting,
    })
    # Matching items share a stock UOM. Repack that exact quantity on both sides.
    common = {
        "qty": qty, "uom": frappe.get_cached_value("Item", source.item, "stock_uom"),
        "conversion_factor": 1, "use_serial_batch_fields": 1,
    }
    entry.append("items", {
        **common, "s_warehouse": warehouse, "item_code": source.item, "batch_no": source.name,
    })
    entry.append("items", {
        **common, "t_warehouse": warehouse, "item_code": row.item_code, "batch_no": batch.name,
        "is_finished_item": 1,
    })
    entry.insert()
    row.batch_no = batch.name
    return entry


def _same_vat_group(seller, buyer):
    # Dana stores the UAE group's registration number on each member company.
    trn = (seller.tax_id or "").strip()
    return (
        seller.country == buyer.country == "United Arab Emirates"
        and len(trn) == 15 and trn.isascii() and trn.isdigit() and trn.startswith("1")
        and trn == (buyer.tax_id or "").strip()
    )


def _exclude_group_vat(invoice):
    # The inter-company mapper and party defaults can each populate a VAT template.
    # Stop for unexpected charges instead of dropping freight or valuation adjustments.
    for tax in invoice.taxes:
        if (
            tax.charge_type != "On Net Total"
            or frappe.get_cached_value("Account", tax.account_head, "account_type") != "Tax"
            or tax.get("category") not in (None, "", "Total")
            or tax.get("add_deduct_tax") == "Deduct"
        ):
            frappe.throw(_("Review the charges on the internal invoice for {0}.").format(invoice.company))
    invoice.set("taxes", [])
    invoice.taxes_and_charges = None
    invoice.dont_update_if_missing.append("taxes_and_charges")
    invoice.flags.dont_auto_add_taxes = True


def _matching_totals(sale, purchase):
    same_group = _same_vat_group(
        frappe.get_cached_doc("Company", sale.company), frappe.get_cached_doc("Company", purchase.company)
    )
    if same_group and any(doc.taxes or doc.total_taxes_and_charges for doc in (sale, purchase)):
        return False

    amounts = ("net_total", "total_taxes_and_charges", "grand_total")
    totals_differ = any(
        flt(sale.get(field), sale.precision(field)) != flt(purchase.get(field), purchase.precision(field))
        for field in amounts
    )
    sale_total = sale.rounded_total or sale.grand_total
    purchase_total = purchase.rounded_total or purchase.grand_total
    return sale.currency == purchase.currency and not totals_differ and sale_total == purchase_total


def _link(doc):
    path = urlsplit(get_url_to_form(doc.doctype, doc.name)).path
    return f'<a href="{escape(path)}">{escape(doc.name)}</a>'


def _review_message(doc, sale, purchase, entry=None):
    lines = [_("The internal invoices differ in amount, currency or tax treatment. No documents for this row were submitted.")]
    for invoice in (sale, purchase):
        lines.append(_("{0} {1} — Net {2}, taxes {3}, total {4}").format(
            _(invoice.doctype), _link(invoice),
            *(fmt_money(invoice.get(field), currency=invoice.currency)
              for field in ("net_total", "total_taxes_and_charges", "grand_total"))
        ))
    if entry:
        lines.append(_("Repack {0}").format(_link(entry)))
    lines.append(_("Review the amounts and VAT, correct and save the drafts, then approve customer invoice {0} "
                   "to submit the linked documents together.").format(_link(doc)))
    return "<br>".join(lines)


def _post_transfer(doc, sale, purchase, entry):
    if not _matching_totals(sale, purchase):
        message = _review_message(doc, sale, purchase, entry)
        if doc.docstatus == 1:
            frappe.throw(message, title=_("Review internal invoices"))
        frappe.msgprint(message, title=_("Review internal invoices"), indicator="orange")
        return False
    for linked in (entry, sale, purchase):
        if linked:
            frappe.flags.dana_submitting_draft = (linked.doctype, linked.name)
            try:
                linked.submit()
            finally:
                frappe.flags.pop("dana_submitting_draft", None)
    if not _matching_totals(sale, purchase):
        frappe.throw(_("Internal totals changed during submission. Review both drafts before approving."))
    return True


def _transfer(doc, row, warehouse, company, qty, posting):
    customers = frappe.get_list(
        "Customer", filters={"represents_company": doc.company, "disabled": 0, "is_internal_customer": 1},
        pluck="name", limit=2,
    )
    if len(customers) != 1:
        frappe.throw(_("Expected one internal customer representing {0}.").format(doc.company))

    item = frappe.get_cached_doc("Item", row.item_code)
    seller = frappe.get_cached_doc("Company", company)
    same_group = _same_vat_group(seller, frappe.get_cached_doc("Company", doc.company))
    sale = frappe.new_doc("Sales Invoice")
    sale.update({
        "company": company, "customer": customers[0], "is_internal_customer": 1,
        "represents_company": doc.company, "currency": seller.default_currency,
        "selling_price_list": frappe.db.get_single_value("Selling Settings", "selling_price_list"),
        "due_date": posting["posting_date"], "set_warehouse": warehouse, "update_stock": 1,
        "ic_target_warehouse": row.warehouse, "ref_unique_id": doc.self_unique_id, **posting,
    })
    sale.append("items", {
        "item_code": item.name, "qty": qty, "uom": item.stock_uom, "conversion_factor": 1,
        "rate": item.valuation_rate, "warehouse": warehouse, "cost_center": seller.cost_center,
        "batch_no": row.batch_no, "use_serial_batch_fields": 1,
    })
    sale.set_missing_values()
    if same_group:
        _exclude_group_vat(sale)
    sale.insert()
    # ERPNext's mapper requires a submitted sale. Build the one-line counterpart
    # from the saved draft so neither side posts before the totals are known.
    validate_inter_company_transaction(sale, sale.doctype)
    details = get_inter_company_details(sale, sale.doctype)
    if details["company"] != doc.company:
        frappe.throw(_("The internal purchase does not match the receiving company."))
    purchase = frappe.new_doc("Purchase Invoice")
    purchase.update({
        "company": doc.company, "supplier": details["party"], "is_internal_supplier": 1,
        "represents_company": company, "inter_company_invoice_reference": sale.name,
        "currency": sale.currency, "buying_price_list": sale.selling_price_list,
        "ignore_pricing_rule": 1, "due_date": sale.due_date, "set_warehouse": row.warehouse,
        "ref_unique_id": doc.self_unique_id, "update_stock": 1, **posting,
    })
    purchase.append("items", {
        "item_code": item.name, "qty": qty, "uom": item.stock_uom, "conversion_factor": 1,
        "sales_invoice_item": sale.items[0].name, "rate": sale.items[0].rate,
        "warehouse": row.warehouse, "batch_no": row.batch_no, "use_serial_batch_fields": 1,
    })
    purchase.set_missing_values()
    if same_group:
        _exclude_group_vat(purchase)
    purchase.insert()
    return sale, purchase


def _apply_selection(doc, row, selection, remaining):
    warehouse = selection.get("warehouse")
    source_company = _warehouse_company(warehouse)
    if _warehouse_company(row.warehouse) != doc.company:
        frappe.throw(_("The destination warehouse must belong to the invoicing company."))
    if (
        not row.batch_no or row.batch_no != selection.get("batch_no")
        or row.item_code != selection.get("item_code") or row.serial_and_batch_bundle
        or row.serial_no or doc.is_return
    ):
        frappe.throw(_("The batch selection has changed. Please select the batch again."))

    batch = frappe.get_doc("Batch", row.batch_no, for_update=True)
    batch.check_permission("read")
    posting = _posting(doc)
    if (
        batch.disabled or (batch.expiry_date and getdate(batch.expiry_date) < getdate(posting["posting_date"]))
        or not _matching_items(row.item_code, batch.item)
    ):
        frappe.throw(_("The selected batch is no longer eligible for row {0}.").format(row.idx))

    factor = get_conversion_factor(row.item_code, row.uom, throw_if_missing=True)["conversion_factor"]
    qty = flt(flt(row.qty) * flt(factor), row.precision("stock_qty"))
    if qty <= 0 or flt(row.conversion_factor) != flt(factor):
        frappe.throw(_("Check the quantity and conversion factor on row {0}.").format(row.idx))
    # Read the balance once per source. Repack and transfer consume stock during
    # this save, whereas ordinary rows consume it only when the invoice is submitted.
    key = (batch.name, warehouse)
    if key not in remaining:
        available = get_batch_qty(
            batch_no=batch.name, warehouse=warehouse, item_code=batch.item,
            posting_date=posting["posting_date"], posting_time=posting["posting_time"],
        )
        already_used = sum(
            flt(other.qty) * flt(other.conversion_factor)
            for other in doc.items
            if (other.batch_no, other.warehouse) == key
            and _state(other).get("dana_batch") != "select"
        )
        remaining[key] = flt(available) - already_used
    remaining[key] = flt(remaining[key] - qty, row.precision("stock_qty"))
    if remaining[key] < 0:
        frappe.throw(_("Insufficient available stock in the selected batch on row {0}.").format(row.idx))

    row.use_serial_batch_fields = 1
    row.o_warehouse = row.o_warehouse or row.warehouse
    row.repack_info = None
    transfer = source_company != doc.company
    repack = batch.item != row.item_code
    if not transfer:
        row.warehouse = warehouse
    if not (repack or transfer):
        return
    if (
        not doc.update_stock or doc.is_internal_customer or row.delivery_note
        or frappe.get_cached_value("Customer", doc.customer, "is_internal_customer")
    ):
        frappe.throw(_("Repack and inter-company selection require an external sale with Update Stock."))

    if not doc.self_unique_id:
        doc.self_unique_id = str(uuid4())
    links = {}
    status = "posted"
    entry = None
    if repack:
        entry = _repack(doc, row, batch, warehouse, source_company, qty, posting)
        links[entry.doctype] = entry.name
    if transfer:
        sale, purchase = _transfer(doc, row, warehouse, source_company, qty, posting)
        links.update({sale.doctype: sale.name, purchase.doctype: purchase.name})
        if not _post_transfer(doc, sale, purchase, entry):
            status = "review"
    elif entry:
        entry.submit()
    row.repack_info = json.dumps({"dana_batch": status, "links": links})


def _state(row):
    if not row.repack_info:
        return {}
    try:
        data = json.loads(row.repack_info)
    except (TypeError, ValueError):
        return {}
    # Historic Tally repack instructions have no discriminator and must never be replayed.
    return data if isinstance(data, dict) and data.get("dana_batch") else {}


def _linked_documents(doc, row):
    # Only call with rows loaded from the database, never references supplied by the browser.
    state = _state(row)
    if state.get("dana_batch") not in ("posted", "review"):
        return
    for doctype in ("Purchase Invoice", "Sales Invoice", "Stock Entry"):
        if name := state["links"].get(doctype):
            linked = frappe.get_doc(doctype, name, for_update=True)
            expected_status = 0 if state["dana_batch"] == "review" else 1
            if not doc.self_unique_id or linked.ref_unique_id != doc.self_unique_id or linked.docstatus != expected_status:
                frappe.throw(_("Check the linked {0} {1} before continuing.").format(_(doctype), name))
            yield linked


def guard_review_draft(doc, method):
    if (doc.doctype, doc.name) in (frappe.flags.dana_submitting_draft, frappe.flags.dana_removing_draft):
        return
    original = doc.get_doc_before_save() or doc
    if not original.ref_unique_id or doc.is_new():
        return
    parents = frappe.get_all("Sales Invoice", filters={
        "self_unique_id": original.ref_unique_id, "docstatus": 0,
    }, pluck="name")
    for parent in parents:
        invoice = frappe.get_doc("Sales Invoice", parent)
        for row in invoice.items:
            state = _state(row)
            if state.get("dana_batch") != "review" or state["links"].get(doc.doctype) != doc.name:
                continue
            # Permit correcting financial details without redirecting the stock transfer.
            fixed = ("ref_unique_id", "company", "customer", "supplier", "inter_company_invoice_reference",
                     "update_stock", "is_return", "ic_target_warehouse")
            stock = ("item_code", "warehouse", "batch_no", "qty", "uom", "conversion_factor",
                     "sales_invoice_item", "serial_and_batch_bundle")
            if (
                method != "validate" or doc.doctype == "Stock Entry" or len(doc.items) != 1
                or any(doc.get(key) != original.get(key) for key in fixed)
                or any(doc.items[0].get(key) != original.items[0].get(key) for key in stock)
            ):
                frappe.throw(_("Manage this draft through customer invoice {0}.").format(_link(invoice)))


def _review_transfer(doc, row, linked):
    sale, purchase = linked["Sales Invoice"], linked["Purchase Invoice"]
    entry = linked.get("Stock Entry")
    for invoice in (sale, purchase):
        invoice.check_permission("read")
        if (len(invoice.items) != 1 or not invoice.update_stock or invoice.is_return
                or invoice.items[0].item_code != row.item_code or invoice.items[0].batch_no != row.batch_no
                or flt(invoice.items[0].stock_qty) != flt(row.stock_qty)):
            frappe.throw(_("Review the item, batch and quantity on {0}.").format(_link(invoice)))
    if (purchase.inter_company_invoice_reference != sale.name or purchase.company != doc.company
            or purchase.items[0].sales_invoice_item != sale.items[0].name
            or purchase.items[0].warehouse != row.warehouse or sale.ic_target_warehouse != row.warehouse
            or not sale.is_internal_customer or not purchase.is_internal_supplier):
        frappe.throw(_("Review the companies and references on {0} and {1}.").format(_link(sale), _link(purchase)))
    if doc.docstatus == 1:
        _post_transfer(doc, sale, purchase, entry)
        row.repack_info = json.dumps({"dana_batch": "posted", "links": _state(row)["links"]})
    elif not _matching_totals(sale, purchase):
        frappe.msgprint(_review_message(doc, sale, purchase, entry),
                        title=_("Review internal invoices"), indicator="orange")


def _reverse_row(doc, row):
    for linked in _linked_documents(doc, row):
        if linked.docstatus == 0:
            frappe.flags.dana_removing_draft = (linked.doctype, linked.name)
            try:
                linked.delete()
            finally:
                frappe.flags.pop("dana_removing_draft", None)
        else:
            linked.cancel()


def prepare_batches(doc, method=None):
    previous = doc.get_doc_before_save()
    old_rows = {row.name: row for row in previous.items} if previous else {}
    doc.self_unique_id = previous.self_unique_id if previous else None
    pending = []
    for row in doc.items:
        old = old_rows.pop(row.name, None)
        state = _state(row)
        if old and _state(old).get("dana_batch") in ("posted", "review"):
            if (
                not doc.update_stock or doc.is_return or doc.is_internal_customer or doc.company != previous.company
                or row.serial_and_batch_bundle or row.serial_no or not row.use_serial_batch_fields
                or any(row.get(key) != old.get(key) for key in (
                    "repack_info", "item_code", "warehouse", "batch_no", "sales_order", "uom",
                    "so_detail", "delivery_note", "dn_detail",
                ))
                or flt(row.qty) != flt(old.qty) or flt(row.conversion_factor) != flt(old.conversion_factor)
            ):
                frappe.throw(_("Remove row {0} and save before replacing its posted batch.").format(row.idx))
            linked = {d.doctype: d for d in _linked_documents(previous, old)}
            if state["dana_batch"] == "review":
                _review_transfer(doc, row, linked)
        elif state.get("dana_batch") == "select":
            pending.append((row, state))
        elif state:
            frappe.throw(_("Please select the batch again on row {0}.").format(row.idx))

    for old in old_rows.values():
        _reverse_row(previous, old)
    remaining = {}
    for row, selection in pending:
        _apply_selection(doc, row, selection, remaining)


def reverse_batches(doc, method):
    if method == "on_trash" and doc.docstatus != 0:
        return
    previous = doc if method == "on_trash" else doc.get_doc_before_save()
    if previous:
        if method == "on_cancel" and previous.self_unique_id:
            _guard_legacy_links(previous)
        for row in reversed(previous.items):
            _reverse_row(previous, row)


def _guard_legacy_links(previous):
    # Imported invoices can share the same legacy key. It can signal a dependency
    # but cannot prove ownership or authorize cancellation of another transaction.
    for doctype in ("Purchase Invoice", "Sales Invoice", "Stock Entry"):
        known = [
            links[doctype] for row in previous.items
            if (links := _state(row).get("links")) and doctype in links
        ]
        filters = {"ref_unique_id": previous.self_unique_id, "docstatus": 1}
        if known:
            filters["name"] = ("not in", known)
        if frappe.db.exists(doctype, filters):
            frappe.throw(
                _("This invoice has a legacy link to a submitted {0}. Review the linked transactions before cancelling.")
                .format(_(doctype))
            )
