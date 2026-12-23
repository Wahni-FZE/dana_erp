import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import frappe

from dana_erp import stock


class TestStockEntryComments(TestCase):
    def setUp(self):
        self.entry = SimpleNamespace(
            append=Mock(),
            custom_comments=None,
            sales_order_number=None,
        )
        self.enterContext(patch.object(frappe, "new_doc", return_value=self.entry))
        self.enterContext(
            patch.object(
                frappe,
                "db",
                SimpleNamespace(
                    exists=lambda *_: True, get_value=lambda *_: "Salesperson"
                ),
            )
        )
        self.enterContext(
            patch.object(frappe, "session", SimpleNamespace(user="stock@example.com"))
        )
        self.enterContext(
            patch.object(
                stock, "_submit_material_entry", side_effect=lambda entry, _: entry
            )
        )
        self.data = {
            "company": "Stock Company",
            "posting_date": "2026-04-01",
            "posting_time": "10:00:00",
            "items": [
                {"item_code": "ITEM-1", "batch_no": "BATCH-1", "qty": 1, "uom": "Nos"}
            ],
            "remarks": "Separate remark",
        }

    def test_receipt_maps_comment_to_stock_entry_comments(self):
        data = {**self.data, "receipt_comments": "Receipt comment"}

        entry = stock.create_material_receipt(json.dumps(data))

        self.assertEqual(
            (entry.custom_comments, entry.sales_order_number),
            ("Receipt comment", None),
        )
        self.assertEqual(entry.remark, "Separate remark")

    def test_issue_uses_the_order_sales_person_even_if_the_client_sends_another(self):
        entry = stock.create_material_issue({
            **self.data,
            "custom_sales_order_no": "SO-1",
            "custom_salesman_name": "Other",
        })

        self.assertEqual(entry.custom_salesman, "Salesperson")

    def test_issue_preview_does_not_substitute_a_sales_team_member(self):
        with patch.object(frappe.db, "get_value", side_effect=[None, None, "Team Member"]):
            self.assertEqual(stock.get_sales_person_by_sales_order("SO-1", include_sales_team="0"), "")
            self.assertEqual(stock.get_sales_person_by_sales_order("SO-1"), "Team Member")

    def test_issue_maps_comment_and_keeps_selected_sales_order(self):
        data = {
            **self.data,
            "issue_comments": "Issue comment",
            "custom_sales_order_no": "SO-1",
        }

        entry = stock.create_material_issue(json.dumps(data))

        self.assertEqual(
            (entry.custom_comments, entry.sales_order_number, entry.sales_order),
            ("Issue comment", "SO-1", "SO-1"),
        )
        self.assertEqual(entry.remark, "Separate remark")

    def test_receipt_allows_omitting_comment(self):
        entry = stock.create_material_receipt(json.dumps(self.data))

        self.assertFalse(entry.custom_comments)
        self.assertFalse(entry.sales_order_number)

    def test_issue_allows_omitting_comment(self):
        data = {**self.data, "custom_sales_order_no": "SO-1"}

        entry = stock.create_material_issue(json.dumps(data))

        self.assertFalse(entry.custom_comments)
        self.assertEqual(entry.sales_order_number, "SO-1")
        self.assertEqual(entry.sales_order, "SO-1")

    def test_issue_without_sales_order_leaves_order_fields_empty(self):
        self.enterContext(patch.object(frappe, "log_error"))
        data = {
            **self.data,
            "issue_comments": "Issue comment",
            "custom_sales_order_no": "",
        }

        entry = stock.create_material_issue(json.dumps(data))

        self.assertEqual(entry.custom_comments, "Issue comment")
        self.assertFalse(entry.sales_order_number)
        self.assertFalse(entry.sales_order)
