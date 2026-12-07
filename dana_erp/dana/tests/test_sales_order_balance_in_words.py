import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import money_in_words


class TestSalesOrderBalanceInWords(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        frappe.db.savepoint("sales_order_balance")
        self.addCleanup(frappe.db.rollback, save_point="sales_order_balance")
        self.addCleanup(frappe.set_user, frappe.session.user)
        self.addCleanup(frappe.cache.delete_value, "fiscal_years")

    def test_save_balance_in_words_and_company_stamp(self):
        suffix = frappe.generate_hash(length=4).upper()
        company = self.make_company(f"Sales Order Balance {suffix}", suffix)
        other_company = self.make_company(
            f"Other Sales Order Balance {suffix}", f"O{suffix}"
        )
        frappe.get_doc(
            doctype="Fiscal Year",
            year=f"Sales Order Balance {suffix}",
            year_start_date="2026-01-01",
            year_end_date="2026-12-31",
            companies=[{"company": company}],
        ).insert()
        sales_person = frappe.get_doc(
            doctype="Sales Person",
            sales_person_name=f"Sales Order Balance {suffix}",
        ).insert()
        customer = frappe.get_doc(
            doctype="Customer",
            customer_name=f"Sales Order Balance {suffix}",
            customer_type="Company",
            customer_group="Commercial",
            territory="All Territories",
            salesperson=sales_person.name,
            registration_type="Regular",
        ).insert()
        price_list = frappe.get_doc(
            doctype="Price List",
            price_list_name=f"Sales Order Balance {suffix}",
            currency="USD",
            selling=1,
        ).insert()
        item = frappe.get_doc(
            doctype="Item",
            item_code=f"Sales Order Balance {suffix}",
            item_group="Products",
            stock_uom="Nos",
            is_stock_item=0,
        ).insert()
        stamp_path = "/files/sales-order-balance-stamp.png"
        frappe.get_doc(
            doctype="SalesPerson Stamp Mapping",
            sales_person=sales_person.name,
            salesperson_company_stamp=[
                {
                    "company": other_company,
                    "stamp_path": "/files/other-company-stamp.png",
                },
                {"company": company, "stamp_path": stamp_path},
            ],
        ).insert()
        sales_user = frappe.get_doc(
            doctype="User",
            email=f"sales-order-balance-{suffix.lower()}@example.com",
            first_name="Sales Order Balance Test",
            send_welcome_email=0,
            roles=[{"role": "Sales User"}],
        ).insert()
        frappe.set_user(sales_user.name)
        address = frappe.get_doc(
            doctype="Address",
            address_title=customer.customer_name,
            address_type="Billing",
            address_line1="1 Test Street",
            city="New York",
            country="United States",
            links=[{"link_doctype": "Customer", "link_name": customer.name}],
        ).insert()
        order = frappe.get_doc(
            doctype="Sales Order",
            company=company,
            customer=customer.name,
            customer_address=address.name,
            shipping_address_name=address.name,
            currency="USD",
            selling_price_list=price_list.name,
            transaction_date="2026-12-01",
            delivery_date="2026-12-10",
            sales_person=sales_person.name,
            items=[{"item_code": item.name, "qty": 1, "rate": 125.50}],
        )

        order.save().reload()

        self.assertEqual(order.docstatus, 0)
        self.assertEqual(order.d_balance_to_be_paid, 0)
        self.assertFalse(order.balance_in_words)
        self.assertEqual(order.stamp_path, stamp_path)

        order.d_balance_to_be_paid = 125.50
        order.save().reload()

        self.assertEqual(order.d_balance_to_be_paid, 125.50)
        self.assertEqual(order.balance_in_words, money_in_words(125.50))
        self.assertEqual(order.stamp_path, stamp_path)

        order.submit().reload()

        self.assertEqual(order.docstatus, 1)
        self.assertEqual(order.balance_in_words, money_in_words(125.50))
        self.assertEqual(order.stamp_path, stamp_path)

    def make_company(self, company_name, abbr):
        return (
            frappe.get_doc(
                doctype="Company",
                company_name=company_name,
                abbr=abbr,
                country="United States",
                default_currency="USD",
                chart_of_accounts="Standard",
            )
            .insert()
            .name
        )
