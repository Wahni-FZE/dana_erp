from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from dana_erp.patches import enable_dana_coil_stock_prepared_report as migration


class TestCoilStockPreparedReport(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        self.report = frappe.get_doc(
            doctype="Report",
            report_name=f"_Test Coil Stock {frappe.generate_hash(length=8)}",
            ref_doctype="Stock Ledger Entry",
            is_standard="No",
            report_type="Custom Report",
            reference_report="Batch-Wise Balance History New",
            module="Dana",
            prepared_report=0,
            json='{"filters":{"from_date":"2021-01-01"}}',
        ).insert()
        self.enterContext(patch.object(migration, "REPORT", self.report.name))

    def test_enables_once_and_preserves_settings(self):
        settings = self.report.json
        migration.execute()
        self.report.reload()
        self.assertEqual(self.report.prepared_report, 1)
        self.assertEqual(self.report.json, settings)
        modified = self.report.modified

        migration.execute()
        self.report.reload()
        self.assertEqual(self.report.modified, modified)

    def test_skips_different_reference_report(self):
        self.report.db_set("reference_report", "Stock Balance")
        migration.execute()
        self.report.reload()
        self.assertEqual(self.report.prepared_report, 0)
