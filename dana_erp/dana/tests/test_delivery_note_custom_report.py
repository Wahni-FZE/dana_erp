import json
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from dana_erp.patches import fix_delivery_note_custom_report as migration


class TestDeliveryNoteCustomReport(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        self.settings = json.dumps(
            {
                "fields": [["name", "Delivery Note"], ["status", "Delivery Note"]],
                "filters": [
                    ["Delivery Note", "status", "!=", "Draft", False],
                    ["Delivery Note", "status", "!=", "Cancelled", False],
                ],
                "page_length": 500,
            }
        )
        self.report = frappe.get_doc(
            doctype="Report",
            report_name=f"_Test Delivery Note {frappe.generate_hash(length=8)}",
            ref_doctype="Delivery Note",
            is_standard="No",
            report_type="Custom Report",
            module="Stock",
            json=self.settings,
        ).insert()
        self.enterContext(patch.object(migration, "REPORT", self.report.name))

    def test_restores_builder_once_and_preserves_settings(self):
        migration.execute()
        self.report.reload()
        self.assertEqual(self.report.report_type, "Report Builder")
        self.assertEqual(self.report.json, self.settings)
        modified = self.report.modified

        migration.execute()
        self.report.reload()
        self.assertEqual(self.report.modified, modified)

    def test_preserves_reports_with_a_reference(self):
        self.report.db_set("reference_report", "Delivery Note Trends")
        migration.execute()
        self.report.reload()
        self.assertEqual(self.report.report_type, "Custom Report")

    def test_skips_other_delivery_note_reports(self):
        with patch.object(migration, "REPORT", self.report.name + " Missing"):
            migration.execute()
            self.assertFalse(frappe.db.exists("Report", migration.REPORT))
        self.report.reload()
        self.assertEqual(self.report.report_type, "Custom Report")

    def test_skips_invalid_or_non_builder_settings(self):
        for settings in (
            "{",
            "[]",
            '{"columns":[]}',
            '{"fields":[]}',
            '{"fields":[["name","Delivery Note"]],"columns":[]}',
        ):
            with self.subTest(settings=settings):
                self.report.db_set("json", settings)
                migration.execute()
                self.report.reload()
                self.assertEqual(self.report.report_type, "Custom Report")
