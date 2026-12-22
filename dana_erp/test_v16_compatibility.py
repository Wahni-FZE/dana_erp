from datetime import datetime
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import frappe

from dana_erp import api, batch_utils, validations


class TestV16Compatibility(TestCase):
    def test_overtime_period_crosses_january(self):
        with patch.object(api, "datetime", wraps=datetime) as clock:
            clock.now.return_value = datetime(2026, 1, 5)
            start, end = api.get_dates()

        self.assertEqual(start, datetime(2025, 12, 1))
        self.assertEqual(end, datetime(2025, 12, 31, 23, 59))

    def test_finish_manufacturing_without_material_transfer(self):
        order = SimpleNamespace(skip_transfer=1, qty=10, produced_qty=3, status="In Process")

        with patch.object(frappe, "get_doc", return_value=order):
            self.assertEqual(api.finish_button_check("TEST-WORK-ORDER"), {"flag": "true", "max": "7.0"})
            order.status = "Stopped"
            self.assertEqual(api.finish_button_check("TEST-WORK-ORDER"), {"flag": "false"})

    def test_batch_caps_quantity_for_the_requested_item_and_warehouse(self):
        item = SimpleNamespace(name="TEST-ITEM", stock_uom="Nos")
        stock_entry = SimpleNamespace(work_order="TEST-WORK-ORDER", from_warehouse="TEST-WAREHOUSE")
        work_order = SimpleNamespace(required_items=[
            SimpleNamespace(item_code=item.name, required_qty=10, transferred_qty=4),
            SimpleNamespace(item_code="TEST-OTHER-ITEM", required_qty=25, transferred_qty=1),
        ])
        batch = SimpleNamespace(item=item.name)
        balances = [
            {"warehouse": stock_entry.from_warehouse, "qty": 5},
            {"warehouse": "TEST-OTHER-WAREHOUSE", "qty": 50},
        ]

        with (
            patch.object(frappe, "get_doc", side_effect=[batch, item, stock_entry, work_order]),
            patch.object(api, "get_batch_balances", return_value=balances),
        ):
            row = api.batch("TEST-BATCH", "TEST-STOCK-ENTRY", stock_entry.from_warehouse)["batch_details"]

        self.assertEqual(row["qty"], 5)
        self.assertEqual(row["warehouse"], stock_entry.from_warehouse)
        self.assertEqual(row["item_code"], item.name)

    def test_print_batch_quantities_preserve_returns_and_legacy_rows(self):
        bundle_row = {"serial_and_batch_bundle": "TEST-BUNDLE", "qty": -3, "conversion_factor": 2}
        entries = [
            SimpleNamespace(batch_no="TEST-A", qty=2),
            SimpleNamespace(batch_no="TEST-A", qty=3),
            SimpleNamespace(batch_no="TEST-B", qty=1),
        ]

        with patch.object(frappe, "get_all", return_value=entries):
            self.assertEqual(batch_utils.get_row_batch_quantities(bundle_row), {"TEST-A": -2.5, "TEST-B": -0.5})

        legacy_row = {"batch_no": "TEST-LEGACY", "qty": 4}
        self.assertEqual(batch_utils.get_row_batch_quantities(legacy_row), {"TEST-LEGACY": 4})

    def test_stock_entry_do_prints_distinct_batches_per_row(self):
        entries = [
            frappe._dict(parent="ONE", batch_no="B-2"),
            frappe._dict(parent="ONE", batch_no="B-1"),
            frappe._dict(parent="ONE", batch_no="B-2"),
            frappe._dict(parent="TWO", batch_no="B-3"),
        ]
        for key in ("print_format", "format"):
            doc = SimpleNamespace(items=[
                frappe._dict(serial_and_batch_bundle="ONE"),
                frappe._dict(serial_and_batch_bundle="TWO", batch_no="OLD"),
                frappe._dict(batch_no="LEGACY"),
                frappe._dict(),
            ])
            with (
                self.subTest(key=key),
                patch.object(frappe, "form_dict", {key: "Stock Entry-DO"}),
                patch.object(frappe, "get_all", return_value=entries) as get_all,
            ):
                batch_utils.set_stock_entry_print_batches(doc, "before_print")
                get_all.assert_called_once()
                self.assertEqual([row.batch_no for row in doc.items], ["B-2, B-1", "B-3", "LEGACY", None])

    def test_standard_stock_entry_print_does_not_expand_batches(self):
        doc = SimpleNamespace(items=[frappe._dict(serial_and_batch_bundle="ONE")])
        with patch.object(frappe, "form_dict", {"format": "Standard"}), patch.object(frappe, "get_all") as get_all:
            batch_utils.set_stock_entry_print_batches(doc, "before_print")
            get_all.assert_not_called()
            self.assertIsNone(doc.items[0].batch_no)

    def test_sales_order_stamp_does_not_commit(self):
        order = SimpleNamespace(company="TEST-COMPANY", sales_person="TEST-SALES-PERSON")
        mapping = SimpleNamespace(salesperson_company_stamp=[
            SimpleNamespace(company="TEST-OTHER-COMPANY", stamp_path="/files/other.png"),
            SimpleNamespace(company=order.company, stamp_path="/files/test-stamp.png"),
        ])
        database = Mock()
        database.exists.return_value = True

        with patch.object(frappe, "db", database), patch.object(frappe, "get_doc", return_value=mapping):
            validations.sales_order_stamp_validation(order, "validate")

        self.assertEqual(order.stamp_path, "/files/test-stamp.png")
        database.commit.assert_not_called()

    def test_unmapped_salesperson_can_validate_a_sales_order(self):
        order = SimpleNamespace(company="TEST-COMPANY", sales_person="TEST-SALES-PERSON")
        database = Mock()
        database.exists.return_value = None

        with patch.object(frappe, "db", database), patch.object(frappe, "get_doc") as get_doc:
            validations.sales_order_stamp_validation(order, "validate")

        get_doc.assert_not_called()
        self.assertFalse(hasattr(order, "stamp_path"))
