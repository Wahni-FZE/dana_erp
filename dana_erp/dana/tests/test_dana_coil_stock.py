from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from dana_erp.patches.fix_dana_coil_stock_booked_on import execute, fix_booked_on_column


class TestDanaCoilStock(TestCase):
    def setUp(self):
        self.column = {
            "fieldname": "booked_on_batch",
            "id": "booked_on_batch",
            "field": "booked_on",
            "fieldtype": "Date",
            "label": "Booked on",
            "doctype": "Batch",
            "link_field": "batch",
            "width": 100,
        }

    def test_repairs_saved_column_once_and_preserves_report_settings(self):
        config = {
            "columns": [
                {"fieldname": "batch", "fieldtype": "Link", "options": "Batch"},
                self.column,
                {"fieldname": "balance_qty", "fieldtype": "Float"},
            ],
            "filters": {"from_date": "2021-01-01", "to_date": "2025-11-22"},
        }
        expected = deepcopy(config)
        expected["columns"][1].update(fieldname="booked_on", id="booked_on")

        self.assertTrue(fix_booked_on_column(config))
        self.assertEqual(config, expected)
        self.assertFalse(fix_booked_on_column(config))
        self.assertEqual(config, expected)

    def test_preserves_an_independent_column_id(self):
        self.column["id"] = "booking_date"
        self.column["link_field"] = {"fieldname": "batch", "names": []}
        config = {"columns": [self.column]}

        self.assertTrue(fix_booked_on_column(config))
        self.assertEqual(config["columns"][0]["fieldname"], "booked_on")
        self.assertEqual(config["columns"][0]["id"], "booking_date")

    def test_skips_unrelated_columns(self):
        config = {
            "columns": [
                dict(self.column, doctype="Item"),
                dict(self.column, link_field="other_batch"),
                dict(self.column, field="another_date"),
                dict(self.column, fieldname="another_date", id="another_date"),
            ]
        }
        original = deepcopy(config)

        self.assertFalse(fix_booked_on_column(config))
        self.assertEqual(config, original)

    @patch("dana_erp.patches.fix_dana_coil_stock_booked_on.frappe")
    def test_skips_missing_invalid_and_already_fixed_reports(self, frappe):
        for saved in (
            None,
            "{",
            '{"columns":1}',
            '{"columns":[{"fieldname":"booked_on"}]}',
        ):
            with self.subTest(saved=saved):
                frappe.db.get_value.return_value = saved
                execute()
                frappe.db.set_value.assert_not_called()
