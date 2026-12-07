# Comprehensive Engineering Specification: DairyDiary — Local Milkman / Dairy Farm Inventory & Billing Web App

## 1. Role & Goal
Build **DairyDiary**, a **complete, self-contained, local-first web application** in **Python (Flask)** for a dairy farmer / milkman to manage customers and dairy products, record daily deliveries, maintain automatic timestamped CSV backups, generate **ReportLab PDF monthly bills** embedded with **fixed-amount UPI payment QR codes**, and share bills via **pre-filled WhatsApp (`wa.me`) links** with a one-click **Windows PDF clipboard copy** helper.

Optimized for development with **GitHub Copilot in VS Code** and frictionless **one-time script setup + daily launch on Windows** for a non-technical client.

---

## 2. Copilot Execution & Environment Rules (VS Code)
When executing commands in VS Code via GitHub Copilot:
- Do **not** assume terminal commands start with a virtual environment already activated.
- Create a local virtual environment at `.venv` (`python -m venv .venv`) and explicitly invoke `.venv\Scripts\python.exe` and `.venv\Scripts\pip.exe` when installing dependencies (`-r requirements.txt`), running the Flask server, or running `test_dairydiary.py`.
- Never install project packages globally unless `.venv` creation fails, and report any missing system Python installation clearly.

---

## 3. Tech Stack & Dependencies
- **Language:** Python 3.10+
- **Web Framework:** `Flask` (server-rendered Jinja2 templates, Post/Redirect/Get pattern, `flash()` notifications)
- **Storage:** Standard library `csv`, `pathlib`, `shutil`, `datetime` (plain UTF-8 CSV files in `data/`)
- **QR Code Generation:** `qrcode[pil]` (generates UPI payment QR PNG in memory via `io.BytesIO`)
- **PDF Generation:** `reportlab` (Platypus `SimpleDocTemplate`, `Paragraph`, `Table`, `TableStyle`, `Spacer`, `Image` — pure Python, no external system binaries needed on Windows)
- **Frontend:** Semantic HTML5 + clean responsive CSS (including `@media print` rules) + minimal Vanilla JS (for async Windows clipboard copy feedback and input UX). Do not use React, Vue, Tailwind CLI, or external CDNs that break offline.

`requirements.txt`:
```text
flask>=3.0.0
qrcode[pil]>=7.4.2
reportlab>=4.1.0

```

---

## 4. Directory & Module Architecture

```text
DairyDiary/
├── app.py                  # Flask application, routes, input validation, PRG redirects, Windows helper endpoints
├── storage.py              # CSV bootstrap, safe read/write helpers, idempotent entry updates, timestamped backups
├── billing.py              # Monthly aggregation, mid-month rate grouping, UPI URI & QR builder, ReportLab PDF builder, wa.me builder
├── test_dairydiary.py        # Automated unittest suite covering storage, backups, billing math, UPI URI, and PDF generation
├── requirements.txt
├── setup_dairydiary.bat      # One-time client setup script: checks Python, creates .venv, installs requirements.txt, initializes folders/CSVs
├── run_dairydiary.bat        # Daily client launcher: verifies .venv exists, opens browser, runs Flask server
├── README.md               # Client & developer guide (one-time setup, daily launch, UPI QR scanning, WhatsApp + Ctrl+V PDF workflow)
├── templates/
│   ├── base.html           # Shared layout, DairyDiary brand header, nav bar, flash alerts, print rules
│   ├── entries.html        # Fast daily delivery grid (active customers x active products)
│   ├── bills.html          # Monthly bill generator, preview, QR display, PDF download, Windows clipboard & WhatsApp actions
│   ├── customers.html      # Add/edit customers, phone validation, active/inactive toggle
│   ├── products.html       # Add/edit dairy products, default rates, active/inactive toggle
│   └── settings.html       # Dairy name, owner phone, UPI ID (VPA), payee name configuration
├── static/
│   └── style.css           # Clean, high-contrast desktop & print stylesheet
├── data/                   # Active CSV database (auto-initialized with headers on first launch)
│   ├── settings.csv
│   ├── customers.csv
│   ├── products.csv
│   └── entries.csv
├── backups/                # Automatic timestamped CSV snapshots: backups/YYYY-MM-DD_HH-MM-SS/
└── bills/                  # Generated ReportLab PDFs: bills/YYYY-MM/<customer_id>_<safe_name>_<YYYY-MM>.pdf

```

---

## 5. CSV Data Schemas & Storage Rules (`storage.py`)

Auto-create `data/`, `backups/`, `bills/`, and any missing CSV files with exact headers at application startup. Always open CSV files with `encoding="utf-8"` and `newline=""`. Support configurable base paths in `storage.py` and `billing.py` so unit tests can run cleanly against temporary directories.

### 5.1 `data/settings.csv`

Headers: `dairy_name,owner_phone,upi_id,upi_payee_name,currency`

* Single configuration row (auto-seed default row with `dairy_name="DairyDiary"` and `currency="INR"` if missing so the app boots cleanly).
* `upi_id`: Payee VPA (`pa`), e.g., `dairydiary@okicici`.
* `upi_payee_name`: Optional override for `pn`; falls back to `dairy_name` if blank.
* `currency`: Defaults to `INR`.

### 5.2 `data/customers.csv`

Headers: `id,name,phone,address,active`

* `id`: Sequential unique ID (`CUST-001`, `CUST-002`, ...). Never reuse deactivated IDs.
* `name`: Required non-empty string.
* `phone`: Strip spaces, dashes, and leading `+91` or `0` to store clean 10-digit Indian mobile numbers (e.g., `9876543210`). Allow blank if customer has no phone, and validate exactly 10 digits when provided.
* `address`: Optional string.
* `active`: `"true"` or `"false"` (default `"true"`).

### 5.3 `data/products.csv`

Headers: `id,name,unit,default_rate,active`

* `id`: Sequential unique ID (`PROD-001`, `PROD-002`, ...).
* `name`: Required string (e.g., `Cow Milk`, `Buffalo Milk`, `Curd`, `Paneer`, `Desi Ghee`).
* `unit`: Required string (e.g., `L`, `kg`, `pkt`).
* `default_rate`: Float >= `0.0` formatted to 2 decimal places.
* `active`: `"true"` or `"false"` (default `"true"`).

### 5.4 `data/entries.csv`

Headers: `date,customer_id,product_id,quantity,rate_applied`

* `date`: Strict ISO format `YYYY-MM-DD`.
* `customer_id`: Foreign key to `customers.csv` (`id`).
* `product_id`: Foreign key to `products.csv` (`id`).
* `quantity`: Float > `0` (e.g., `1.5`, `2.0`). Never store `0` or blank rows.
* `rate_applied`: Float >= `0` captured at the moment of entry so future changes to `products.csv` (`default_rate`) never alter historical bills.

### 5.5 Backup & Write Integrity Rules

1. **Automatic Timestamped Backups:** Before modifying `entries.csv`, `customers.csv`, `products.csv`, or `settings.csv`, copy all existing CSVs in `data/` to `backups/YYYY-MM-DD_HH-MM-SS/` (if folder already exists within the same second, append `_1`, `_2`, etc.).
2. **Idempotent Daily Entry Save:** When saving entries for a given `target_date` (`YYYY-MM-DD`):
* Validate all submitted quantities and rates (`>= 0`, valid numbers). If invalid, abort without touching `entries.csv` and flash a descriptive error.
* Trigger a backup of `data/`.
* Filter out all existing rows in `entries.csv` where `row["date"] == target_date`.
* Append all newly submitted rows where `quantity > 0`.


3. **Soft Deactivation Only:** Never hard-delete customers or products that may exist in `entries.csv`; toggle `active` between `"true"` and `"false"`.

---

## 6. Core Workflows & Routes (`app.py` & `billing.py`)

### 6.1 Home & Settings (`/` and `/settings` — `GET`, `POST`)

* `/` redirects (`302`) cleanly to `/entries`.
* `/settings` lets the user edit `dairy_name`, `owner_phone`, `upi_id`, and `upi_payee_name`.
* Show a persistent warning banner on `/bills` if `upi_id` is blank.

### 6.2 Customers (`/customers` — `GET`, `POST`) & Products (`/products` — `GET`, `POST`)

* Add new customer/product, edit details/rates, and toggle `active` status.
* Reject duplicate product names (case-insensitive) and malformed phone numbers (must be blank or exactly 10 digits after normalizing `+91`/`0`).

### 6.3 Fast Daily Entry Grid (`/entries` — `GET`, `POST`)

* Query param `?date=YYYY-MM-DD` (defaults to today's local date; validate date string and fallback safely if malformed).
* Display a single compact table: rows = active customers (sorted by name or ID), columns = active products (showing name, unit, and default rate).
* Pre-fill inputs with existing quantities from `entries.csv` for that `date` so editing a past day is effortless.
* Allow an optional per-cell or per-product rate override input (defaulting to existing entry's `rate_applied` if editing, otherwise product's `default_rate`).
* Submit via `POST` -> save idempotently -> `flash("Saved entries for YYYY-MM-DD")` -> redirect (`302`) to `/entries?date=YYYY-MM-DD`.

### 6.4 Monthly Bill Calculation & Fixed-Amount UPI QR (`/bills` — `GET`, `POST`)

* Controls: Customer dropdown (include all customers who have entries in that month OR are active) and Month picker (`YYYY-MM`, defaulting to current month).
* **Aggregation Logic (`billing.py`):**
* Filter `entries.csv` where `customer_id == selected_customer` and `date.startswith(f"{month}-")`.
* **Itemized Summary:** Group by `(product_id, rate_applied)` so mid-month price revisions appear as separate line items (e.g., `Cow Milk @ Rs. 60.00` and `Cow Milk @ Rs. 62.00`). Compute `total_qty` and `line_total = round(total_qty * rate_applied, 2)`.
* **Daily Delivery Log:** Chronological list of deliveries (`date`, `product_name`, `quantity`, `unit`, `rate_applied`, `amount`).
* **Grand Total:** `grand_total = round(sum(item["line_total"] for item in summary_items), 2)`.


* **UPI Payment URI & QR Generation (`billing.py`):**
* Only generate QR when `upi_id` is configured AND `grand_total > 0`.
* Build URI using `urllib.parse.urlencode` (with `quote_via=urllib.parse.quote` so spaces encode as `%20` for maximum UPI app compatibility):
* `pa`: `settings.upi_id.strip()`
* `pn`: `(settings.upi_payee_name or settings.dairy_name or "DairyDiary").strip()`
* `am`: `f"{grand_total:.2f}"` (strictly 2 decimal places, locks exact payable amount in GPay/PhonePe/Paytm/BHIM)
* `cu`: `"INR"`
* `tn`: `f"DairyDiary Bill {month} {customer.name}"[:45]`


* Final URI format: `upi://pay?<encoded_query_string>`.
* Generate QR PNG in memory (`io.BytesIO`, `box_size=8`, `border=2`) using `qrcode.make(...)`. Return both base64 data URI (for HTML `<img>`) and fresh `BytesIO` stream (for ReportLab).



### 6.5 ReportLab PDF Invoice Generation (`billing.py`)

Whenever a bill is viewed/generated for a customer and month (with entries > 0), generate and overwrite `bills/YYYY-MM/<customer_id>_<sanitized_customer_name>_<YYYY-MM>.pdf`:

* **Font & Currency Safety:** Use standard ReportLab built-in fonts (`Helvetica`, `Helvetica-Bold`) and format currency as `Rs. 1,450.00` (avoid raw Unicode rupee symbol glyph boxes in standard Helvetica).
* **PDF Layout (`A4` page size, clean margins):**
1. **Header Section:** Dairy Name (bold, 16pt), `DairyDiary` sub-label, Owner Phone & UPI ID, Invoice Title (`MONTHLY DAIRY BILL - YYYY-MM`), and Generated Date.
2. **Customer Box:** Customer Name, Customer ID, Phone, Address.
3. **Itemized Summary Table:** Columns: `Product`, `Unit`, `Total Qty`, `Rate (Rs.)`, `Amount (Rs.)`. Styled header row, right-aligned numeric columns, bold **Grand Total** footer row.
4. **Payment & UPI QR Section (Side-by-Side Table):**
* Left cell: Bold **Total Amount Payable: Rs. X,XXX.XX**, Payee Name, UPI ID (`pa`), Billing Month, and clear instruction: *"Scan this QR code with GPay, PhonePe, Paytm, or any UPI app. The exact bill amount is pre-filled."* (If `upi_id` is not set, show a clear payment note instead of crashing).
* Right cell: Embedded ReportLab `Image` of the fixed-amount UPI QR code (`1.6 inch x 1.6 inch`).


5. **Daily Delivery Log Table:** Compact table listing `Date`, `Item`, `Qty`, `Rate`, `Total` for full customer transparency.


* Expose routes:
* `/bills/download/<month>/<filename>` to view/download the PDF in browser (validate path traversal safely).
* `/bills/copy-pdf` (`POST`, local-only check `request.remote_addr in ("127.0.0.1", "::1")`) running Windows PowerShell `Set-Clipboard -Path "<abs_pdf_path>"` via `subprocess.run` (with graceful error handling on non-Windows OS).
* `/bills/open-folder/<month>` (`POST`, local-only check) calling `os.startfile(folder_path)` on Windows so the client can open `bills/YYYY-MM/` in File Explorer in one click.



### 6.6 Pre-Filled WhatsApp (`wa.me`) Link + Windows One-Paste Flow

* Build `wa.me` URL when customer has a valid 10-digit `phone`:
* Message template:
```text
Hello <Customer Name>,
Here is your DairyDiary bill for <YYYY-MM> from <Dairy Name>:
- Cow Milk: 30.0 L @ Rs. 60.00 = Rs. 1800.00
(one bullet line per itemized summary row)
*Total Payable: Rs. <grand_total:.2f>*

Please find the detailed PDF bill attached. You can scan the QR code inside the PDF to pay the exact amount via UPI.

```


* Encode with `urllib.parse.quote` and construct `https://wa.me/91<phone>?text=<encoded_text>`.


* On the `/bills` UI, present a clear 2-step action bar:
1. **Button 1 — "Copy PDF for WhatsApp"** (calls `/bills/copy-pdf` via `fetch()` and shows instant status: *"PDF copied! Now click Open WhatsApp and press Ctrl+V"*).
2. **Button 2 — "Open WhatsApp"** (`target="_blank"` link to `wa.me` URL; disabled with tooltip if customer phone is missing).
3. **Secondary Links:** "Download / View PDF", "Print Page", and "Open Bills Folder".



---

## 7. One-Time Setup Script, Daily Launcher & Tests

* **`setup_dairydiary.bat` (Run Once by Client):**
* Checks if `python` (or `py -3`) is available; if missing, prints clear instructions to install Python 3.10+ from python.org ("Add Python to PATH") and pauses (`pause`).
* Creates `.venv` if it does not already exist (`python -m venv .venv`).
* Upgrades `pip` inside `.venv` and runs `.venv\Scripts\pip.exe install -r requirements.txt`.
* Runs `.venv\Scripts\python.exe -c "import storage; storage.init_storage()"` to create `data/`, `backups/`, `bills/`, and initial CSV headers.
* Prints a clear success message telling the client they only need to run `setup_dairydiary.bat` once, and from now on should double-click `run_dairydiary.bat`.


* **`run_dairydiary.bat` (Run Daily by Client):**
* Checks if `.venv\Scripts\python.exe` exists; if not, tells the user to run `setup_dairydiary.bat` first and pauses.
* Opens `http://127.0.0.1:5000` after a short delay (`start "" cmd /c "timeout /t 2 /nobreak >nul && start http://127.0.0.1:5000"`) and runs `.venv\Scripts\python.exe app.py`.


* **`test_dairydiary.py`:**
* Automated `unittest` suite using temporary directories (`tempfile.TemporaryDirectory`) verifying:
1. Auto-initialization of `data/` and all four CSV headers.
2. Phone normalization (`+91 98765-43210`, `09876543210`, `9876543210` -> `9876543210`; invalid lengths rejected).
3. Idempotent daily entry saves (no duplicates on re-save, zero/blank omitted, negative numbers rejected) and timestamped backup creation in `backups/`.
4. Mid-month rate change aggregation into separate summary rows with accurate `grand_total`.
5. Fixed-amount UPI URI encoding (`%20` spaces, 2-decimal `am`, `cu=INR`).
6. ReportLab PDF generation (`%PDF-` header, saved in `bills/YYYY-MM/`) both with a valid UPI QR code and when `upi_id` is blank.




* **`README.md`:**
* Clear setup and daily usage instructions for **DairyDiary** written for both a developer and a non-technical dairy owner on Windows.

