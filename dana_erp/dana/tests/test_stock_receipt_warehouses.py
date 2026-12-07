from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import frappe

from dana_erp import stock


class TestStockReceiptWarehouses(TestCase):
    def setUp(self):
        batch = SimpleNamespace(item="ITEM-1", batch_desc="Existing batch")
        self.get_doc = self.enterContext(
            patch.object(frappe, "get_doc", return_value=batch)
        )
        self.balances = self.enterContext(
            patch.object(stock, "get_batch_balances", return_value=[])
        )
        self.company = self.enterContext(
            patch.object(
                frappe.defaults, "get_global_default", return_value="Receipt Company"
            )
        )
        self.warehouses = self.enterContext(
            patch.object(
                frappe, "get_list", return_value=["Receipts - RC", "Stores - RC"]
            )
        )

    def test_receipt_lists_eligible_destinations_separately_from_zero_balance(self):
        self.balances.return_value = [frappe._dict(warehouse="Depleted - RC", qty=0)]

        details = stock.get_batch_details("BATCH-1", include_receipt_destinations="1")[
            "message"
        ]

        self.assertEqual(details["item_code"], "ITEM-1")
        self.assertEqual(details["batch_qty"], 0)
        self.assertEqual(details["warehouses"], [])
        self.assertEqual(
            details["receipt_destinations"], ["Receipts - RC", "Stores - RC"]
        )
        self.company.assert_called_once_with("company")
        self.warehouses.assert_called_once_with(
            "Warehouse",
            filters={"company": "Receipt Company", "disabled": 0, "is_group": 0},
            order_by="name asc",
            pluck="name",
        )

    def test_receipt_without_eligible_warehouses_has_no_destinations(self):
        self.warehouses.return_value = []

        details = stock.get_batch_details("BATCH-1", include_receipt_destinations="1")[
            "message"
        ]

        self.assertEqual(details["receipt_destinations"], [])
        self.assertEqual(details["warehouses"], [])

    def test_receipt_without_a_company_has_no_destinations(self):
        self.company.return_value = None

        details = stock.get_batch_details("BATCH-1", include_receipt_destinations="1")[
            "message"
        ]

        self.assertEqual(details["receipt_destinations"], [])
        self.warehouses.assert_not_called()

    def test_default_lookup_of_depleted_batch_only_returns_balances(self):
        for options in ({}, {"include_receipt_destinations": "0"}):
            with self.subTest(options=options):
                details = stock.get_batch_details("BATCH-1", **options)["message"]

                self.assertEqual(details["batch_qty"], 0)
                self.assertEqual(details["warehouses"], [])
                self.assertNotIn("receipt_destinations", details)
        self.warehouses.assert_not_called()

    def test_stocked_batch_keeps_lookup_details_for_both_callers(self):
        self.balances.return_value = [
            frappe._dict(warehouse="First - RC", qty=2),
            frappe._dict(warehouse="Second - RC", qty=5),
        ]

        default_details = stock.get_batch_details("BATCH-1")["message"]
        receipt_details = stock.get_batch_details(
            "BATCH-1", include_receipt_destinations="1"
        )["message"]

        self.assertEqual(receipt_details, default_details)
        self.assertEqual(default_details["custom_comments"], "Existing batch")
        self.assertEqual(default_details["batch_qty"], 7)
        self.assertEqual(
            default_details["warehouses"],
            [
                {"warehouse": "First - RC", "available_qty": 2},
                {"warehouse": "Second - RC", "available_qty": 5},
            ],
        )
        self.assertNotIn("receipt_destinations", receipt_details)
        self.warehouses.assert_not_called()

    def test_unknown_batch_does_not_offer_destinations(self):
        self.get_doc.side_effect = frappe.DoesNotExistError

        with patch.object(stock, "_", side_effect=str):
            reply = stock.get_batch_details(
                "UNKNOWN-BATCH", include_receipt_destinations="1"
            )

        self.assertEqual(reply, {"status": "error", "message": "Batch not found"})
        self.warehouses.assert_not_called()
