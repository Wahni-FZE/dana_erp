import json
from collections import Counter
from unittest import TestCase
from unittest.mock import patch

import frappe
from frappe.api import handle
from frappe.app import make_form_dict
from werkzeug.wrappers import Request


class TestBatchLinkQuery(TestCase):
    def setUp(self):
        frappe.db.savepoint("batch_link_query")
        self.addCleanup(frappe.db.rollback, save_point="batch_link_query")
        self.prefix = f"Test Batch Link {frappe.generate_hash(length=10)}"
        self.user = f"{self.prefix.replace(' ', '-').lower()}@example.com"
        self.addCleanup(frappe.clear_cache, user=self.user)
        self.addCleanup(frappe.set_user, frappe.session.user)
        self.insert(
            "User", self.user, email=self.user, enabled=1, user_type="System User"
        )
        self.insert(
            "Has Role",
            f"{self.prefix}-role",
            parent=self.user,
            parenttype="User",
            parentfield="roles",
            role="Item Manager",
        )
        self.item = f"{self.prefix}-item"
        self.other_item = f"{self.prefix}-other"
        for index, item in enumerate((self.item, self.other_item)):
            self.insert("Item", item, item_code=item, has_batch_no=1, is_stock_item=1)
            self.insert(
                "User Permission",
                f"{self.prefix}-perm-{index}",
                user=self.user,
                allow="Item",
                for_value=item,
                applicable_for="Batch",
                apply_to_all_doctypes=0,
            )
        self.warehouse = f"{self.prefix}-warehouse"
        self.negative_warehouse = f"{self.prefix}-negative-warehouse"
        for warehouse in (self.warehouse, self.negative_warehouse):
            self.insert("Warehouse", warehouse, warehouse_name=warehouse)
        frappe.set_user(self.user)

    def test_link_filters_and_pages_eligible_batches(self):
        self.make_batches()
        self.assertEqual(self.search(self.item, "Match"), [self.first, self.second])
        self.assertEqual(self.search(self.item, "Match", page_length=1), [self.first])
        self.assertEqual(
            self.search(self.item, "Match", start=1, page_length=1), [self.second]
        )
        self.assertEqual(self.search(self.item, "Match", start=2, page_length=1), [])
        self.assertEqual(self.search(self.item, "Match-07"), [self.second])
        self.assertEqual(
            self.search(self.item, ""), [self.first, self.second, self.other_text]
        )
        self.assertEqual(self.search(self.other_item, "Match"), [self.off_item])
        self.assertEqual(self.search(None, "Match"), [])

    def test_legacy_aliases_keep_shapes_and_bound_ledger_reads(self):
        self.make_batches()
        with patch.object(frappe.db, "sql", wraps=frappe.db.sql) as sql:
            self.assertEqual(
                self.rpc(
                    "dana.api.get_valid_batches_of_item", item_code=self.other_item
                ),
                [{"name": ""}, {"name": self.off_item}],
            )
        one_item_reads = self.count_stock_reads(sql)

        with patch.object(frappe.db, "sql", wraps=frappe.db.sql) as sql:
            self.assertEqual(
                self.rpc("dana.api.get_valid_batches_of_item", item_code=self.item),
                [
                    {"name": ""},
                    {"name": self.other_text},
                    {"name": self.second},
                    {"name": self.first},
                ],
            )
        self.assertEqual(self.count_stock_reads(sql), one_item_reads)
        self.assertEqual(
            one_item_reads, {"Batch": 1, "Stock Ledger Entry": 2, "Warehouse": 1}
        )

        all_names = [self.off_item, self.other_text, self.second, self.first]
        self.assertEqual(self.rpc("dana.api.get_valid_batches"), all_names)
        self.assertEqual(
            self.rpc("dana.api.get_valid_batches_of_item"),
            [{"name": name} for name in ["", *all_names]],
        )

    def search(self, item, txt, **paging):
        return [
            row["value"]
            for row in self.rpc(
                "frappe.desk.search.search_link",
                doctype="Batch",
                query="dana_erp.batch_utils.search_valid_batches",
                filters=json.dumps({"item_code": item} if item else {}),
                txt=txt,
                **paging,
            )
        ]

    def rpc(self, method, **args):
        request = Request.from_values(path=f"/api/method/{method}", query_string=args)
        with (
            patch.object(frappe.local, "request", request, create=True),
            patch.object(frappe.local, "response", frappe._dict()),
            patch.object(frappe.local, "form_dict", frappe._dict()),
        ):
            make_form_dict(request)
            response = handle(request)
        self.assertEqual(response.status_code, 200)
        return response.json["message"]

    def count_stock_reads(self, sql):
        tables = (
            "Batch",
            "Stock Ledger Entry",
            "Warehouse",
            "POS Invoice",
            "Stock Reservation Entry",
        )
        counts = Counter()
        for call in sql.call_args_list:
            query = str(call.args[0]).upper()
            for table in tables:
                if f"FROM `TAB{table.upper()}`" in query:
                    counts[table] += 1
        return counts

    def make_batches(self):
        self.batch(1, disabled=1, qty=4)
        self.batch(2, stored=0, qty=4)
        self.batch(3)
        zero_net = self.batch(4, qty=4)
        self.ledger(zero_net, -4, warehouse=self.negative_warehouse)
        negative_net = self.batch(5, qty=4)
        self.ledger(negative_net, -5, warehouse=self.negative_warehouse)
        self.first = self.batch(6, qty=4, expiry_date="2020-01-01")
        self.ledger(self.first, -1, warehouse=self.negative_warehouse)
        self.second = self.batch(7)
        bundle = f"{self.second}-bundle"
        self.insert(
            "Serial and Batch Bundle",
            bundle,
            item_code=self.item,
            warehouse=self.warehouse,
            type_of_transaction="Inward",
            docstatus=1,
        )
        self.insert(
            "Serial and Batch Entry",
            f"{bundle}-entry",
            parent=bundle,
            parenttype="Serial and Batch Bundle",
            parentfield="entries",
            batch_no=self.second,
            warehouse=self.warehouse,
            qty=3,
            docstatus=1,
        )
        self.ledger(self.second, 3, bundle=bundle)
        self.other_text = self.batch(8, qty=2, label="Other")
        self.off_item = self.batch(9, qty=1, item=self.other_item)

    def batch(self, index, *, qty=None, stored=4, item=None, label="Match", **fields):
        name = f"{self.prefix}-{label}-{index:02}"
        item = item or self.item
        self.insert(
            "Batch",
            name,
            batch_id=name,
            item=item,
            batch_qty=stored,
            creation=f"2020-02-{index:02} 00:00:00",
            **fields,
        )
        if qty is not None:
            self.ledger(name, qty, item=item)
        return name

    def ledger(self, batch, qty, *, item=None, warehouse=None, bundle=None):
        self.insert(
            "Stock Ledger Entry",
            frappe.generate_hash(length=20),
            item_code=item or self.item,
            warehouse=warehouse or self.warehouse,
            posting_date="2020-03-01",
            posting_time="00:00:00",
            posting_datetime="2020-03-01 00:00:00",
            docstatus=1,
            is_cancelled=0,
            actual_qty=qty,
            batch_no=None if bundle else batch,
            serial_and_batch_bundle=bundle,
        )

    def insert(self, doctype, name, **fields):
        frappe.get_doc({"doctype": doctype, "name": name, **fields}).db_insert()
