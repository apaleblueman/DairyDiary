import csv
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import billing
import storage
import app as dairy_app


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.base_dir = Path(self.temp_dir.name)
        storage.init_storage(self.base_dir)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_initializes_directories_and_csv_headers(self):
        for directory in ("data", "backups", "bills"):
            self.assertTrue((self.base_dir / directory).is_dir())

        expected = {
            "settings.csv": [
                "dairy_name", "owner_phone", "upi_id", "upi_payee_name", "currency"
            ],
            "customers.csv": ["id", "name", "phone", "address", "active"],
            "products.csv": ["id", "name", "unit", "default_rate", "active"],
            "entries.csv": [
                "date", "customer_id", "product_id", "quantity", "rate_applied"
            ],
        }
        for filename, headers in expected.items():
            with (self.base_dir / "data" / filename).open(
                encoding="utf-8", newline=""
            ) as file:
                reader = csv.reader(file)
                self.assertEqual(next(reader), headers)

        self.assertEqual(storage.get_settings(self.base_dir)["dairy_name"], "DairyDiary")
        self.assertEqual(storage.get_settings(self.base_dir)["currency"], "INR")

    def test_normalizes_indian_phone_numbers_and_rejects_invalid_lengths(self):
        self.assertEqual(storage.normalize_phone("+91 98765-43210"), "9876543210")
        self.assertEqual(storage.normalize_phone("09876543210"), "9876543210")
        self.assertEqual(storage.normalize_phone("9876543210"), "9876543210")
        self.assertEqual(storage.normalize_phone(""), "")
        for invalid in ("12345", "+92 9876543210", "abcdefghij"):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    storage.normalize_phone(invalid)

    def test_daily_entry_saves_replace_date_and_create_timestamped_backups(self):
        storage.write_csv("customers", [{
            "id": "CUST-001", "name": "First Customer", "phone": "",
            "address": "", "active": "true",
        }, {
            "id": "CUST-002", "name": "Second Customer", "phone": "",
            "address": "", "active": "true",
        }], self.base_dir, backup=False)
        storage.write_csv("products", [{
            "id": "PROD-001", "name": "Milk", "unit": "L",
            "default_rate": "60.00", "active": "true",
        }, {
            "id": "PROD-002", "name": "Curd", "unit": "kg",
            "default_rate": "40.00", "active": "true",
        }], self.base_dir, backup=False)
        entries = [
            {
                "date": "2026-03-02",
                "customer_id": "CUST-001",
                "product_id": "PROD-001",
                "quantity": "1.5",
                "rate_applied": "60",
            },
            {
                "date": "2026-03-02",
                "customer_id": "CUST-001",
                "product_id": "PROD-002",
                "quantity": "0",
                "rate_applied": "40",
            },
            {
                "date": "2026-03-02",
                "customer_id": "CUST-002",
                "product_id": "PROD-001",
                "quantity": "",
                "rate_applied": "",
            },
        ]
        storage.save_entries("2026-03-02", entries, self.base_dir)
        storage.save_entries("2026-03-02", entries, self.base_dir)
        saved = storage.read_csv("entries", self.base_dir)
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]["quantity"], "1.5")
        self.assertEqual(saved[0]["rate_applied"], "60.00")
        self.assertTrue(list((self.base_dir / "backups").glob("*/entries.csv")))
        self.assertTrue(list((self.base_dir / "backups").glob("*/customers.csv")))

    def test_invalid_entry_does_not_modify_file_or_create_backup(self):
        original = storage.read_csv("entries", self.base_dir)
        with self.assertRaises(ValueError):
            storage.save_entries(
                "2026-03-02",
                [{
                    "customer_id": "CUST-001",
                    "product_id": "PROD-001",
                    "quantity": "-1",
                    "rate_applied": "60",
                }],
                self.base_dir,
            )
        self.assertEqual(storage.read_csv("entries", self.base_dir), original)
        self.assertEqual(list((self.base_dir / "backups").iterdir()), [])

    def test_backup_names_are_unique_within_a_second(self):
        storage.write_csv("customers", [], self.base_dir)
        storage.write_csv("customers", [], self.base_dir)
        backups = list((self.base_dir / "backups").iterdir())
        self.assertEqual(len(backups), 2)
        self.assertTrue(any(path.name.endswith("_1") for path in backups))


class BillingTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.base_dir = Path(self.temp_dir.name)
        storage.init_storage(self.base_dir)
        self.customer = {
            "id": "CUST-001",
            "name": "Asha Rao",
            "phone": "9876543210",
            "address": "Main Street",
        }
        self.products = [
            {"id": "PROD-001", "name": "Cow Milk", "unit": "L"},
        ]
        self.entries = [
            {"date": "2026-03-01", "customer_id": "CUST-001",
             "product_id": "PROD-001", "quantity": "2", "rate_applied": "60"},
            {"date": "2026-03-15", "customer_id": "CUST-001",
             "product_id": "PROD-001", "quantity": "3", "rate_applied": "62"},
            {"date": "2026-03-20", "customer_id": "CUST-001",
             "product_id": "PROD-001", "quantity": "1", "rate_applied": "60"},
        ]
        self.settings = {
            "dairy_name": "Green Dairy",
            "owner_phone": "9876543210",
            "upi_id": "green@upi",
            "upi_payee_name": "Green Dairy",
            "currency": "INR",
        }

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_mid_month_rate_change_aggregation_and_total(self):
        bill = billing.calculate_monthly_bill(
            "CUST-001", "2026-03", self.entries,
            [self.customer], self.products
        )
        self.assertEqual(len(bill["summary_items"]), 2)
        self.assertEqual(
            [(item["total_qty"], item["rate_applied"], item["line_total"])
             for item in bill["summary_items"]],
            [(3.0, 60.0, 180.0), (3.0, 62.0, 186.0)],
        )
        self.assertEqual(bill["grand_total"], 366.0)
        self.assertEqual(len(bill["deliveries"]), 3)

    def test_fixed_amount_upi_uri_uses_percent20_and_two_decimal_amount(self):
        uri = billing.build_upi_uri(self.settings, "2026-03", self.customer, 366)
        self.assertIn("Green%20Dairy", uri)
        self.assertIn("DairyDiary%20Bill", uri)
        query = parse_qs(urlparse(uri).query)
        self.assertEqual(query["am"], ["366.00"])
        self.assertEqual(query["cu"], ["INR"])
        self.assertEqual(query["pa"], ["green@upi"])
        self.assertIsNone(
            billing.build_upi_uri(
                {**self.settings, "upi_id": ""}, "2026-03", self.customer, 366
            )
        )
        data_uri, stream = billing.generate_upi_qr(uri)
        self.assertTrue(data_uri.startswith("data:image/png;base64,"))
        self.assertEqual(stream.read(8), b"\x89PNG\r\n\x1a\n")
        stream.close()

    def test_pdf_generation_with_and_without_upi_qr(self):
        bill = billing.calculate_monthly_bill(
            "CUST-001", "2026-03", self.entries,
            [self.customer], self.products
        )
        uri = billing.build_upi_uri(
            self.settings, "2026-03", self.customer, bill["grand_total"]
        )
        _, stream = billing.generate_upi_qr(uri)
        pdf_path = billing.generate_bill_pdf(
            self.customer, "2026-03", bill["summary_items"], bill["deliveries"],
            bill["grand_total"], self.settings, self.base_dir, stream
        )
        self.assertEqual(pdf_path.parent, self.base_dir / "bills" / "2026-03")
        self.assertTrue(pdf_path.name.startswith("CUST-001_Asha_Rao_"))
        self.assertTrue(pdf_path.read_bytes().startswith(b"%PDF-"))
        stream.close()

        no_upi_path = billing.generate_bill_pdf(
            self.customer, "2026-03", bill["summary_items"], bill["deliveries"],
            bill["grand_total"], {**self.settings, "upi_id": ""}, self.base_dir
        )
        self.assertTrue(no_upi_path.read_bytes().startswith(b"%PDF-"))

    def test_whatsapp_link_contains_customer_and_bill_message(self):
        bill = billing.calculate_monthly_bill(
            "CUST-001", "2026-03", self.entries,
            [self.customer], self.products
        )
        url = billing.build_whatsapp_url(
            self.customer, "2026-03", "Green Dairy",
            bill["summary_items"], bill["grand_total"]
        )
        self.assertTrue(url.startswith("https://wa.me/919876543210?text="))
        self.assertIn("Total%20Payable", url)
        self.assertIn("Green%20Dairy", url)
        self.assertIsNone(
            billing.build_whatsapp_url(
                {**self.customer, "phone": ""}, "2026-03", "Green Dairy",
                bill["summary_items"], bill["grand_total"]
            )
        )


class FlaskWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        dairy_app.BASE_DIR = Path(self.temp_dir.name)
        storage.init_storage(dairy_app.BASE_DIR)
        dairy_app.app.config.update(TESTING=True)
        self.client = dairy_app.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_customer_product_entry_bill_and_download_flow(self):
        self.assertEqual(self.client.get("/").status_code, 302)
        for route in ("/entries", "/customers", "/products", "/settings", "/bills"):
            with self.subTest(route=route):
                self.assertEqual(self.client.get(route).status_code, 200)

        self.client.post("/customers", data={
            "name": "Asha Rao", "phone": "+91 98765-43210", "address": "Farm Road",
        })
        self.client.post("/products", data={
            "name": "Cow Milk", "unit": "L", "default_rate": "60",
        })
        self.client.post("/settings", data={
            "dairy_name": "Green Dairy", "owner_phone": "",
            "upi_id": "green@upi", "upi_payee_name": "Green Dairy",
        })
        response = self.client.post("/entries", data={
            "date": "2026-03-01",
            "quantity|CUST-001|PROD-001": "2",
            "rate|CUST-001|PROD-001": "60",
        })
        self.assertEqual(response.status_code, 302)
        page = self.client.get("/bills?month=2026-03&customer_id=CUST-001")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"Rs. 120.00", page.data)
        self.assertIn(b"Copy PDF for WhatsApp", page.data)
        filename = "CUST-001_Asha_Rao_2026-03.pdf"
        download = self.client.get(f"/bills/download/2026-03/{filename}")
        self.assertEqual(download.status_code, 200)
        self.assertTrue(download.data.startswith(b"%PDF-"))
        self.assertEqual(
            self.client.get("/bills/download/2026-03/../../README.md").status_code,
            404,
        )
        storage.save_customer({
            **storage.get_customer("CUST-001", dairy_app.BASE_DIR),
            "active": "false",
        }, dairy_app.BASE_DIR)
        self.client.post("/entries", data={"date": "2026-03-01"})
        self.assertEqual(
            len(storage.read_csv("entries", dairy_app.BASE_DIR)),
            1,
            "Editing a date must retain rows excluded from the active-only grid.",
        )


if __name__ == "__main__":
    unittest.main()
