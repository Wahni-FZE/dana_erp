import frappe
from frappe.cache_manager import clear_defaults_cache
from frappe.tests import IntegrationTestCase
from frappe.utils import get_defaults, money_in_words
from frappe.utils.nestedset import get_root_of


class TestSalesOrderBalanceInWords(IntegrationTestCase):
    def setUp(self):
        super().setUp()
        frappe.db.savepoint("sales_order_balance")
        self.addCleanup(clear_defaults_cache)
        self.addCleanup(frappe.db.rollback, save_point="sales_order_balance")
        self.addCleanup(frappe.set_user, frappe.session.user)
        self.addCleanup(frappe.cache.delete_value, "fiscal_years")

    def test_save_balance_in_words_and_company_stamp(self):
        frappe.defaults.set_global_default("currency", "EUR")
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
        customer_group = frappe.get_doc(
            doctype="Customer Group",
            customer_group_name=f"Sales Order Balance Group {suffix}",
            parent_customer_group=get_root_of("Customer Group"),
        ).insert()
        territory = frappe.get_doc(
            doctype="Territory",
            territory_name=f"Sales Order Balance {suffix}",
            parent_territory=get_root_of("Territory"),
        ).insert()
        customer = frappe.get_doc(
            doctype="Customer",
            customer_name=f"Sales Order Balance {suffix}",
            customer_type="Company",
            customer_group=customer_group.name,
            territory=territory.name,
            salesperson=sales_person.name,
            registration_type="Regular",
        ).insert()
        price_list = frappe.get_doc(
            doctype="Price List",
            price_list_name=f"Sales Order Balance {suffix}",
            currency="USD",
            selling=1,
        ).insert()
        item_group = frappe.get_doc(
            doctype="Item Group",
            item_group_name=f"Sales Order Balance {suffix}",
            parent_item_group=get_root_of("Item Group"),
        ).insert()
        item = frappe.get_doc(
            doctype="Item",
            item_code=f"Sales Order Balance {suffix}",
            item_group=item_group.name,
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
        self.assertEqual(get_defaults("currency"), "EUR")
        self.assertEqual(order.currency, "USD")
        expected_words = money_in_words(125.50, "USD")
        with self.subTest(balance=125.50):
            self.assertEqual(order.balance_in_words, expected_words)
        self.assertEqual(order.stamp_path, stamp_path)

        for balance in (0, None):
            with self.subTest(balance=balance):
                order.d_balance_to_be_paid = balance
                order.save().reload()
                self.assertEqual(order.d_balance_to_be_paid, 0)
                self.assertFalse(order.balance_in_words)

            order.d_balance_to_be_paid = 125.50
            order.save().reload()

        order.submit().reload()

        self.assertEqual(order.docstatus, 1)
        self.assertEqual(order.stamp_path, stamp_path)
        self.assertEqual(order.balance_in_words, expected_words)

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
