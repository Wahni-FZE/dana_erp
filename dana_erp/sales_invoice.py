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
from erpnext.stock.get_item_details import get_batch_qty_taken_by_rows, get_conversion_factor, get_row_stock_qty
from erpnext.stock.utils import get_incoming_rate


def set_tax_in_words(doc, method=None):
    doc.total_tax_in_words = money_in_words(doc.total_taxes_and_charges, doc.currency)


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


def _is_group_vat(tax, company):
    account = frappe.get_cached_doc("Account", tax.account_head)
    return (
        account.company == company and account.account_type == "Tax"
        and account.account_name in ("VAT 5%", "VAT Zero", "VAT Exempted")
        and tax.charge_type == "On Net Total"
        and tax.get("category") in (None, "", "Total")
        and tax.get("add_deduct_tax") != "Deduct"
        and not tax.included_in_print_rate
    )


def _exclude_group_vat(invoice):
    # A mixed template can contain dependent charges. Preserve it intact for review.
    if any(not _is_group_vat(tax, invoice.company) for tax in invoice.taxes):
        return
    invoice.set("taxes", [])
    invoice.taxes_and_charges = None
    invoice.dont_update_if_missing.append("taxes_and_charges")
    invoice.flags.dont_auto_add_taxes = True


def _matching_totals(sale, purchase):
    if sale.net_total <= 0 or purchase.net_total <= 0:
        return False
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


def _review_message(doc, sale, purchase, entry=None, review_price=False):
    lines = [_("Review the internal amounts, currency and charges. No documents for this row were submitted.")]
    if review_price:
        item = sale.items[0]
        lines.append(_("The item valuation is missing or differs from stock cost. Check the agreed transfer "
                       "price on both drafts before approval. Proposed rate: {0} {1} per {2}.").format(
            escape(sale.currency), flt(item.rate, item.precision("rate")), escape(item.uom)
        ))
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


def _transfer_rate(item_code, batch_no, warehouse, company, qty, posting, entry):
    if entry:
        # The new batch has no ledger yet. ERPNext has costed the finished row on insert.
        rate = next(line.valuation_rate for line in entry.items if line.is_finished_item)
    else:
        rate = get_incoming_rate({
            "item_code": item_code, "batch_no": batch_no, "warehouse": warehouse,
            "company": company, "qty": -qty, "voucher_type": "Sales Invoice", **posting,
        }, fallbacks=False)
    if flt(rate) <= 0:
        frappe.throw(_("No positive stock valuation is available for batch {0} in {1}.").format(batch_no, warehouse))
    return rate


def _check_posted_cost(sale, review_price):
    # A reviewed commercial price can differ from inventory cost.
    item = sale.items[0]
    movement = frappe.db.get_value("Stock Ledger Entry", {
        "voucher_type": sale.doctype, "voucher_no": sale.name, "voucher_detail_no": item.name,
        "warehouse": item.warehouse, "is_cancelled": 0,
    }, ["actual_qty", "stock_value_difference"], as_dict=True)
    if not movement or flt(movement.actual_qty) != -flt(item.stock_qty):
        frappe.throw(_("Check the outgoing stock quantity for {0}.").format(_link(sale)))
    cost = -flt(movement.stock_value_difference)
    # Unit prices and extended amounts are rounded independently by ERPNext.
    tolerance = (item.stock_qty * 10 ** -item.precision("rate") + 10 ** -sale.precision("base_net_total")) / 2
    if cost <= 0 or (not review_price and abs(sale.base_net_total - cost) > tolerance + 1e-9):
        frappe.throw(_("Stock cost for {0} is now {1}. Review the transfer price before continuing.").format(
            item.batch_no, fmt_money(cost, currency=sale.currency)
        ))


def _check_receipt(purchase):
    item = purchase.items[0]
    if (flt(item.received_qty) != flt(item.qty) or flt(item.rejected_qty)
            or item.rejected_serial_and_batch_bundle):
        frappe.throw(_("Receive exactly the transferred quantity without rejections on {0}.").format(_link(purchase)))


def _post_transfer(doc, sale, purchase, entry, *, review_price, reviewed=False):
    _check_receipt(purchase)
    if (review_price and not reviewed) or not _matching_totals(sale, purchase):
        message = _review_message(doc, sale, purchase, entry, review_price)
        if doc.docstatus == 1:
            frappe.throw(message, title=_("Review internal invoices"))
        frappe.msgprint(message, title=_("Review internal invoices"), indicator="orange")
        return False
    for linked in (entry, sale, purchase):
        if linked:
            frappe.flags.dana_submitting_draft = (linked.doctype, linked.name)
            try:
                linked.submit()
                if linked is sale:
                    _check_posted_cost(sale, review_price)
                elif linked is purchase:
                    _check_receipt(purchase)
            finally:
                frappe.flags.pop("dana_submitting_draft", None)
    if not _matching_totals(sale, purchase):
        frappe.throw(_("Internal totals changed during submission. Review both drafts before approving."))
    return True


def _transfer(doc, row, warehouse, company, qty, posting, entry):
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
        "ignore_pricing_rule": 1,
        "ic_target_warehouse": row.warehouse, "ref_unique_id": doc.self_unique_id, **posting,
    })
    cost = _transfer_rate(item.name, row.batch_no, warehouse, company, qty, posting, entry)
    sale.append("items", {
        "item_code": item.name, "qty": qty, "uom": item.stock_uom, "conversion_factor": 1,
        "rate": cost,
        "warehouse": warehouse, "cost_center": seller.cost_center,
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
    precision = sale.items[0].precision("rate")
    review_price = not item.valuation_rate or flt(item.valuation_rate, precision) != flt(cost, precision)
    return sale, purchase, review_price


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
        taken = get_batch_qty_taken_by_rows(doc, batch.item, warehouse)
        already_used = sum(amount for name, amount in taken if name == batch.name)
        # The helper includes pending direct batch rows. Debit those exactly once below.
        pending = sum(
            get_row_stock_qty(other, batch.item) for other in doc.items
            if other.batch_no == batch.name and other.warehouse in (None, "", warehouse)
            and _state(other).get("dana_batch") == "select"
        )
        remaining[key] = flt(available) - already_used + pending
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
    review_price = False
    entry = None
    if repack:
        entry = _repack(doc, row, batch, warehouse, source_company, qty, posting)
        links[entry.doctype] = entry.name
    if transfer:
        sale, purchase, review_price = _transfer(doc, row, warehouse, source_company, qty, posting, entry)
        links.update({sale.doctype: sale.name, purchase.doctype: purchase.name})
        if not _post_transfer(doc, sale, purchase, entry, review_price=review_price):
            status = "review"
    elif entry:
        entry.submit()
    row.repack_info = json.dumps({"dana_batch": status, "links": links, "review_price": review_price})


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


def _owning_invoice(doc, status):
    original = doc.get_doc_before_save() or doc
    if not original.ref_unique_id or doc.is_new():
        return
    parents = frappe.get_all("Sales Invoice", filters={
        "self_unique_id": original.ref_unique_id, "docstatus": ("in", [0, 1]),
    }, pluck="name")
    for parent in parents:
        invoice = frappe.get_doc("Sales Invoice", parent)
        for row in invoice.items:
            state = _state(row)
            if state.get("dana_batch") == status and state["links"].get(doc.doctype) == doc.name:
                return invoice


def guard_linked_cancellation(doc, method=None):
    if frappe.flags.dana_cancelling_link == (doc.doctype, doc.name):
        return
    if invoice := _owning_invoice(doc, "posted"):
        frappe.throw(_("Reverse this transaction through customer invoice {0}.").format(_link(invoice)))


def guard_review_draft(doc, method):
    if (doc.doctype, doc.name) in (frappe.flags.dana_submitting_draft, frappe.flags.dana_removing_draft):
        return
    invoice = _owning_invoice(doc, "review")
    if not invoice:
        return
    original = doc.get_doc_before_save() or doc
    # Permit correcting financial details without redirecting the stock transfer.
    fixed = ("ref_unique_id", "company", "customer", "supplier", "inter_company_invoice_reference",
             "update_stock", "is_return", "ic_target_warehouse", "set_posting_time")
    stock = ("item_code", "warehouse", "batch_no", "qty", "uom", "conversion_factor",
             "sales_invoice_item", "serial_and_batch_bundle", "received_qty", "rejected_qty",
             "rejected_warehouse", "rejected_serial_and_batch_bundle")
    if (
        method != "validate" or doc.doctype == "Stock Entry" or len(doc.items) != 1
        or any(doc.get(key) != original.get(key) for key in fixed)
        or getdate(doc.posting_date) != getdate(original.posting_date)
        or get_time(doc.posting_time) != get_time(original.posting_time)
        or any(doc.items[0].get(key) != original.items[0].get(key) for key in stock)
    ):
        frappe.throw(_("Manage this draft through customer invoice {0}.").format(_link(invoice)))
    if doc.doctype == "Purchase Invoice":
        _check_receipt(doc)


def _review_transfer(doc, row, linked):
    sale, purchase = linked["Sales Invoice"], linked["Purchase Invoice"]
    review_price = _state(row).get("review_price", False)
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
        _post_transfer(doc, sale, purchase, entry, review_price=review_price, reviewed=True)
        row.repack_info = json.dumps({"dana_batch": "posted", "links": _state(row)["links"]})
    elif review_price or not _matching_totals(sale, purchase):
        frappe.msgprint(_review_message(doc, sale, purchase, entry, review_price),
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
            frappe.flags.dana_cancelling_link = (linked.doctype, linked.name)
            try:
                linked.cancel()
            finally:
                frappe.flags.pop("dana_cancelling_link", None)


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
