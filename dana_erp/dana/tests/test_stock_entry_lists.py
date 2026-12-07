from datetime import date

import frappe
from frappe.client import get_list
from frappe.model.meta import clear_meta_cache
from frappe.permissions import setup_custom_perms
from frappe.tests import IntegrationTestCase


class TestStockEntryLists(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        frappe.db.savepoint("stock_entry_lists")
        self.addCleanup(clear_meta_cache, "Stock Entry")
        self.addCleanup(frappe.db.rollback, save_point="stock_entry_lists")
        self.addCleanup(frappe.set_user, frappe.session.user)

        if not frappe.db.exists("Role", "v3"):
            frappe.get_doc(doctype="Role", role_name="v3").insert()

        self.prefix = f"LIST-{frappe.generate_hash(length=10)}"
        self.user = (
            frappe.get_doc(
                doctype="User",
                email=f"{self.prefix.lower()}@example.com",
                first_name="Stock Portal List Test",
                send_welcome_email=0,
                roles=[{"role": "v3"}],
            )
            .insert()
            .name
        )

        setup_custom_perms("Stock Entry")
        frappe.db.set_value(
            "Custom DocPerm",
            {
                "parent": "Stock Entry",
                "permlevel": 0,
                "role": ["in", frappe.get_roles(self.user)],
            },
            {"read": 0, "select": 0},
            update_modified=False,
        )
        clear_meta_cache("Stock Entry")

    def insert_entry(self, entry_type, suffix, posting_date):
        # Only the parent fields participate in the list query.
        entry = frappe.new_doc("Stock Entry")
        entry.name = f"{self.prefix}-{suffix}"
        entry.stock_entry_type = entry_type
        entry.purpose = entry_type
        entry.posting_date = posting_date
        entry.db_insert()
        return entry.name

    def test_v3_lists_stock_entries_with_limited_fields(self):
        posting_date = date(2026, 12, 1)
        receipt = self.insert_entry("Material Receipt", "REC", posting_date)
        issue = self.insert_entry("Material Issue", "ISS", posting_date)
        frappe.set_user(self.user)

        # Sharing an unrelated entry can let the native list open.
        try:
            native_rows = get_list(
                "Stock Entry",
                fields=["name"],
                filters={"name": ["in", [receipt, issue]]},
            )
        except frappe.PermissionError:
            pass
        else:
            self.assertEqual(native_rows, [])

        method = "dana_erp.stock.get_stock_entry_list"
        self.assertTrue(
            hasattr(frappe.get_module("dana_erp.stock"), "get_stock_entry_list")
        )
        list_entries = frappe.get_attr(method)
        frappe.is_whitelisted(list_entries)
        for entry_type, name in (
            ("Material Receipt", receipt),
            ("Material Issue", issue),
        ):
            with self.subTest(entry_type=entry_type):
                self.assertEqual(
                    list_entries(entry_type, search=self.prefix),
                    [{"name": name, "posting_date": posting_date, "docstatus": 0}],
                )
        with self.assertRaises(frappe.ValidationError):
            list_entries("Material Transfer", search=self.prefix)

    def test_v3_receipts_are_sorted_and_paged_on_the_server(self):
        posting_date = date(2026, 12, 1)
        same_day = [
            self.insert_entry("Material Receipt", f"REC-{index:02}", posting_date)
            for index in range(21)
        ]
        oldest = self.insert_entry("Material Receipt", "REC-99", date(2026, 11, 30))
        frappe.set_user(self.user)
        list_entries = frappe.get_attr("dana_erp.stock.get_stock_entry_list")

        first = list_entries("Material Receipt", search=self.prefix)
        second = list_entries("Material Receipt", search=self.prefix, start=20)

        self.assertEqual([row.name for row in first], same_day[::-1])
        self.assertEqual([row.name for row in second], [same_day[0], oldest])
