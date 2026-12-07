from datetime import date

import frappe
from erpnext.manufacturing.doctype.work_order.work_order import (
    make_stock_entry as make_work_order_stock_entry,
)
from erpnext.stock.doctype.stock_entry.stock_entry_utils import make_stock_entry
from frappe.tests import IntegrationTestCase

POSTING_DATE = "2026-12-01"
BOOKING_FIELDS = ("booked_for", "booked_on", "batch_desc")
BOOKING_VALUES = ("Sales Test", date(2026, 12, 1), "Booking test")


class TestStockEntryBooking(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        frappe.db.savepoint("stock_entry_booking")
        self.addCleanup(frappe.db.rollback, save_point="stock_entry_booking")
        self.addCleanup(frappe.set_user, frappe.session.user)

        suffix = frappe.generate_hash(length=4).upper()
        self.company = (
            frappe.get_doc(
                doctype="Company",
                company_name=f"Stock Entry Booking {suffix}",
                abbr=suffix,
                country="United States",
                default_currency="USD",
                chart_of_accounts="Standard",
            )
            .insert()
            .name
        )
        self.warehouse = f"Stores - {suffix}"
        self.finished_warehouse = f"Finished Goods - {suffix}"
        frappe.get_doc(
            doctype="Fiscal Year",
            year=f"Stock Entry Booking {suffix}",
            year_start_date="2026-01-01",
            year_end_date="2026-12-31",
            companies=[{"company": self.company}],
        ).insert()
        self.addCleanup(frappe.cache.delete_value, "fiscal_years")

        self.stock_user = (
            frappe.get_doc(
                doctype="User",
                email=f"stock-entry-booking-{suffix.lower()}@example.com",
                first_name="Stock Entry Booking Test",
                send_welcome_email=0,
                roles=[
                    {"role": "Stock Manager"},
                    {"role": "Stock User"},
                    {"role": "v3"},
                ],
            )
            .insert()
            .name
        )

    def test_rm_booking_persists_batch_details_on_submit(self):
        entry = self.make_batch_receipt(rm_booking=1)

        entry.submit()
        entry.reload()

        self.assertEqual(entry.docstatus, 1)
        self.assertEqual(
            tuple(entry.items[0].get(field) for field in BOOKING_FIELDS), BOOKING_VALUES
        )

    def test_receipt_without_rm_booking_leaves_batch_details_blank(self):
        entry = self.make_batch_receipt(rm_booking=0)

        entry.submit()
        entry.reload()

        self.assertEqual(entry.docstatus, 1)
        self.assertEqual(
            tuple(entry.items[0].get(field) for field in BOOKING_FIELDS),
            (None, None, None),
        )

    def test_manufacture_for_work_order_still_reports_consumption(self):
        raw_material = self.make_item(valuation_rate=10)
        finished_item = self.make_item()
        bom = frappe.get_doc(
            doctype="BOM",
            item=finished_item.name,
            company=self.company,
            quantity=1,
            items=[{"item_code": raw_material.name, "qty": 2}],
        ).insert()
        bom.submit()

        work_order = frappe.get_doc(
            doctype="Work Order",
            production_item=finished_item.name,
            bom_no=bom.name,
            company=self.company,
            qty=1,
            source_warehouse=self.warehouse,
            fg_warehouse=self.finished_warehouse,
            skip_transfer=1,
        ).insert()
        work_order.submit()
        frappe.set_user(self.stock_user)
        make_stock_entry(
            item_code=raw_material.name,
            qty=2,
            rate=10,
            target=self.warehouse,
            posting_date=POSTING_DATE,
            posting_time="09:00:00",
        )
        entry = frappe.get_doc(
            make_work_order_stock_entry(work_order.name, "Manufacture", qty=1)
        )
        entry.set_posting_time = 1
        entry.posting_date = POSTING_DATE
        entry.posting_time = "10:00:00"
        entry.items[0].qty = 1
        entry.insert()
        message_count = len(frappe.message_log)

        entry.submit()
        entry.reload()

        self.assertEqual(entry.docstatus, 1)
        self.assertIn(
            f"{raw_material.name} is underconsumed by-1.0 {raw_material.stock_uom}",
            [
                message.message.strip()
                for message in frappe.message_log[message_count:]
                if message.title == "Details"
            ],
        )

    def make_batch_receipt(self, rm_booking):
        frappe.db.set_single_value(
            "Stock Settings",
            {"enable_serial_and_batch_no_for_item": 1, "use_serial_batch_fields": 1},
        )
        item = self.make_item(has_batch_no=1)
        sales_person, booked_on, batch_desc = BOOKING_VALUES
        batch = frappe.get_doc(
            doctype="Batch",
            item=item.name,
            batch_id=item.name,
            booked_for_salesperson=sales_person,
            booked_on=booked_on,
            batch_desc=batch_desc,
        ).insert()
        frappe.set_user(self.stock_user)
        entry = make_stock_entry(
            item_code=item.name,
            target=self.warehouse,
            qty=1,
            rate=10,
            batch_no=batch.name,
            use_serial_batch_fields=1,
            posting_date=POSTING_DATE,
            posting_time="10:00:00",
            do_not_save=True,
        )
        entry.rm_booking = rm_booking
        entry.insert()
        entry.items[0].booked_on = None
        entry.save().reload()
        self.assertEqual(entry.docstatus, 0)
        self.assertEqual(entry.items[0].batch_no, batch.name)
        self.assertEqual(
            tuple(entry.items[0].get(field) for field in BOOKING_FIELDS),
            (None, None, None),
        )
        return entry

    def make_item(self, **fields):
        return frappe.get_doc(
            doctype="Item",
            item_code=frappe.generate_hash(length=16),
            item_group="Products",
            stock_uom="Nos",
            **fields,
        ).insert()
