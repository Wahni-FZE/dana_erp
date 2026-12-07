from unittest.mock import patch

import frappe
from erpnext.stock.doctype.stock_entry.stock_entry_utils import make_stock_entry
from frappe.desk.query_report import run
from frappe.tests import IntegrationTestCase

REPORT = "Batch-Wise Balance History New"
QUANTITY_FIELDS = ("opening_qty", "in_qty", "out_qty", "balance_qty")
BOOKING_FIELDS = ("booked_for_salesperson", "batch_desc")


class TestBatchWiseBalanceHistoryNew(IntegrationTestCase):
    def test_batch_metadata_in_native_report(self):
        frappe.db.savepoint("batch_balance_history")
        self.addCleanup(frappe.db.rollback, save_point="batch_balance_history")
        self.addCleanup(frappe.set_user, frappe.session.user)
        self.addCleanup(frappe.cache.delete_value, "fiscal_years")

        suffix = frappe.generate_hash(length=5).upper()
        company = frappe.get_doc(
            doctype="Company",
            company_name=f"Batch Balance {suffix}",
            abbr=suffix,
            country="United States",
            default_currency="USD",
            chart_of_accounts="Standard",
        ).insert()
        warehouse = f"Stores - {company.abbr}"
        frappe.get_doc(
            doctype="Fiscal Year",
            year=company.name,
            year_start_date="2026-01-01",
            year_end_date="2026-12-31",
            companies=[{"company": company.name}],
        ).insert()
        frappe.db.set_single_value(
            "Stock Settings", "enable_serial_and_batch_no_for_item", 1
        )
        item = frappe.get_doc(
            doctype="Item",
            item_code=f"Batch Balance {suffix}",
            item_group="Products",
            stock_uom="Nos",
            has_batch_no=1,
        ).insert()
        booked_batch = frappe.get_doc(
            doctype="Batch",
            batch_id=f"{suffix}-Booked",
            item=item.name,
            booked_for_salesperson="Sales Test",
            batch_desc="Booking test",
        ).insert()
        blank_batch = frappe.get_doc(
            doctype="Batch", batch_id=f"{suffix}-Blank", item=item.name
        ).insert()
        for batch, qty, date, time, locations in (
            (booked_batch, 6, "2026-12-01", "09:00:00", {"target": warehouse}),
            (booked_batch, 4, "2026-12-02", "09:00:00", {"target": warehouse}),
            (booked_batch, 2, "2026-12-02", "10:00:00", {"source": warehouse}),
            (blank_batch, 3, "2026-12-02", "11:00:00", {"target": warehouse}),
        ):
            make_stock_entry(
                item_code=item.name,
                batch_no=batch.name,
                qty=qty,
                rate=10,
                posting_date=date,
                posting_time=time,
                **locations,
            )

        reader = frappe.get_doc(
            doctype="User",
            email=f"batch-report-{suffix.lower()}@example.com",
            first_name="Batch Report Test",
            send_welcome_email=0,
            roles=[{"role": "Stock User"}, {"role": "Item Manager"}],
        ).insert()
        frappe.set_user(reader.name)
        filters = {
            "company": company.name,
            "item_code": item.name,
            "warehouse": warehouse,
            "from_date": "2026-12-02",
            "to_date": "2026-12-02",
        }
        with patch.object(frappe, "get_list", wraps=frappe.get_list) as get_list:
            report = run(REPORT, filters=filters, ignore_prepared_report=True)

        columns = report["columns"]
        batch_index = next(
            i for i, column in enumerate(columns) if column["fieldname"] == "batch"
        )
        self.assertEqual(
            [column["fieldname"] for column in columns[batch_index : batch_index + 3]],
            ["batch", *BOOKING_FIELDS],
        )
        self.assertEqual(columns[batch_index]["fieldtype"], "Link")
        self.assertEqual(columns[batch_index]["options"], "Batch")
        self.assertEqual(
            [
                (column["label"], column["fieldtype"])
                for column in columns[batch_index + 1 : batch_index + 3]
            ],
            [("Booked For Salesperson", "Data"), ("Batch Desc", "Data")],
        )
        rows = {row["batch"]: row for row in report["result"]}
        self.assertEqual(list(rows), [blank_batch.name, booked_batch.name])
        self.assertEqual(
            tuple(
                rows[booked_batch.name][field]
                for field in BOOKING_FIELDS + QUANTITY_FIELDS
            ),
            ("Sales Test", "Booking test", 6, 4, 2, 8),
        )
        self.assertFalse(any(rows[blank_batch.name][field] for field in BOOKING_FIELDS))
        self.assertEqual(
            tuple(rows[blank_batch.name][field] for field in QUANTITY_FIELDS),
            (0, 3, 0, 3),
        )
        batch_fetches = [
            call for call in get_list.call_args_list if call.args == ("Batch",)
        ]
        self.assertEqual(len(batch_fetches), 1)
        self.assertCountEqual(
            batch_fetches[0].kwargs["filters"]["name"][1],
            [blank_batch.name, booked_batch.name],
        )

        filtered = run(
            REPORT,
            filters={**filters, "batch_no": booked_batch.name},
            ignore_prepared_report=True,
        )
        self.assertEqual(filtered["result"], [rows[booked_batch.name]])
        with patch.object(frappe, "get_list", wraps=frappe.get_list) as get_list:
            empty = run(
                REPORT,
                filters={**filters, "to_date": "2026-11-30", "from_date": "2026-11-30"},
                ignore_prepared_report=True,
            )
        self.assertEqual(empty["result"], [])
        self.assertFalse(
            any(call.args == ("Batch",) for call in get_list.call_args_list)
        )
