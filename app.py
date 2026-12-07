"""Local-first Flask application for DairyDiary."""

import os
import re
import secrets
import subprocess
from datetime import date, datetime
from pathlib import Path

from flask import (
    Flask,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    url_for,
)

import billing
import storage


BASE_DIR = Path(__file__).resolve().parent
app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("DAIRYDIARY_SECRET_KEY") or secrets.token_hex(32)
storage.init_storage(BASE_DIR)


def _month_is_valid(month):
    if not re.fullmatch(r"\d{4}-\d{2}", month or ""):
        return False
    try:
        datetime.strptime(month, "%Y-%m")
    except ValueError:
        return False
    return True


def _local_request():
    return request.remote_addr in ("127.0.0.1", "::1")


def _settings():
    return storage.get_settings(BASE_DIR)


@app.get("/")
def home():
    return redirect(url_for("entries"), code=302)


@app.route("/settings", methods=["GET", "POST"])
def settings_page():
    if request.method == "POST":
        try:
            storage.save_settings({
                "dairy_name": request.form.get("dairy_name", ""),
                "owner_phone": request.form.get("owner_phone", ""),
                "upi_id": request.form.get("upi_id", ""),
                "upi_payee_name": request.form.get("upi_payee_name", ""),
                "currency": "INR",
            }, BASE_DIR)
            flash("Settings saved.", "success")
            return redirect(url_for("settings_page"))
        except ValueError as error:
            flash(str(error), "error")
    return render_template("settings.html", settings=_settings())


@app.route("/customers", methods=["GET", "POST"])
def customers_page():
    if request.method == "POST":
        try:
            customer_id = request.form.get("id", "").strip()
            if request.form.get("action") == "toggle" and customer_id:
                customer = storage.get_customer(customer_id, BASE_DIR)
                if customer is None:
                    raise ValueError("Customer was not found.")
                customer["active"] = "false" if customer["active"] == "true" else "true"
            else:
                customer = {
                    "id": customer_id,
                    "name": request.form.get("name", ""),
                    "phone": request.form.get("phone", ""),
                    "address": request.form.get("address", ""),
                    "active": request.form.get("active", "true"),
                }
            storage.save_customer(customer, BASE_DIR)
            flash("Customer saved.", "success")
            return redirect(url_for("customers_page"))
        except ValueError as error:
            flash(str(error), "error")
    customers = sorted(storage.read_csv("customers", BASE_DIR), key=lambda row: row["name"].casefold())
    return render_template("customers.html", customers=customers)


@app.route("/products", methods=["GET", "POST"])
def products_page():
    if request.method == "POST":
        try:
            product_id = request.form.get("id", "").strip()
            if request.form.get("action") == "toggle" and product_id:
                product = storage.get_product(product_id, BASE_DIR)
                if product is None:
                    raise ValueError("Product was not found.")
                product["active"] = "false" if product["active"] == "true" else "true"
            else:
                product = {
                    "id": product_id,
                    "name": request.form.get("name", ""),
                    "unit": request.form.get("unit", ""),
                    "default_rate": request.form.get("default_rate", ""),
                    "active": request.form.get("active", "true"),
                }
            storage.save_product(product, BASE_DIR)
            flash("Product saved.", "success")
            return redirect(url_for("products_page"))
        except ValueError as error:
            flash(str(error), "error")
    products = sorted(storage.read_csv("products", BASE_DIR), key=lambda row: row["name"].casefold())
    return render_template("products.html", products=products)


@app.route("/entries", methods=["GET", "POST"])
def entries():
    if request.method == "POST":
        target_date = request.form.get("date", "")
        try:
            submitted = []
            active_customer_ids = {
                row["id"] for row in storage.read_csv("customers", BASE_DIR)
                if row["active"] == "true"
            }
            active_product_ids = {
                row["id"] for row in storage.read_csv("products", BASE_DIR)
                if row["active"] == "true"
            }
            existing_for_date = [
                row for row in storage.read_csv("entries", BASE_DIR)
                if row["date"] == target_date
            ]
            for row in existing_for_date:
                if (
                    row["customer_id"] not in active_customer_ids
                    or row["product_id"] not in active_product_ids
                ):
                    submitted.append(row)
            for key, quantity in request.form.items():
                match = re.fullmatch(r"quantity\|([^|]+)\|([^|]+)", key)
                if not match:
                    continue
                customer_id, product_id = match.groups()
                submitted.append({
                    "customer_id": customer_id,
                    "product_id": product_id,
                    "quantity": quantity,
                    "rate_applied": request.form.get(
                        f"rate|{customer_id}|{product_id}", ""
                    ),
                })
            storage.save_entries(target_date, submitted, BASE_DIR)
            flash(f"Saved entries for {target_date}", "success")
            return redirect(url_for("entries", date=target_date))
        except ValueError as error:
            flash(str(error), "error")
            return redirect(url_for("entries", date=target_date or date.today().isoformat()))

    selected_date = request.args.get("date", date.today().isoformat())
    try:
        parsed_date = date.fromisoformat(selected_date)
        if parsed_date.isoformat() != selected_date:
            raise ValueError
    except ValueError:
        selected_date = date.today().isoformat()
        flash("Invalid date. Showing today's entries instead.", "error")
    customers = sorted(
        [row for row in storage.read_csv("customers", BASE_DIR) if row["active"] == "true"],
        key=lambda row: row["name"].casefold(),
    )
    products = sorted(
        [row for row in storage.read_csv("products", BASE_DIR) if row["active"] == "true"],
        key=lambda row: row["name"].casefold(),
    )
    current_entries = {
        (row["customer_id"], row["product_id"]): row
        for row in storage.read_csv("entries", BASE_DIR)
        if row["date"] == selected_date
    }
    return render_template(
        "entries.html",
        selected_date=selected_date,
        customers=customers,
        products=products,
        current_entries=current_entries,
    )


@app.route("/bills", methods=["GET", "POST"])
def bills():
    month = request.values.get("month", date.today().strftime("%Y-%m"))
    if not _month_is_valid(month):
        month = date.today().strftime("%Y-%m")
        flash("Invalid month. Showing the current month instead.", "error")
    entries_rows = storage.read_csv("entries", BASE_DIR)
    customers = storage.read_csv("customers", BASE_DIR)
    products = storage.read_csv("products", BASE_DIR)
    customer_ids_with_entries = {
        row["customer_id"] for row in entries_rows if row["date"].startswith(f"{month}-")
    }
    available_customers = sorted(
        [
            row for row in customers
            if row["active"] == "true" or row["id"] in customer_ids_with_entries
        ],
        key=lambda row: row["name"].casefold(),
    )
    selected_id = request.values.get("customer_id", "")
    if not any(row["id"] == selected_id for row in available_customers):
        selected_id = available_customers[0]["id"] if available_customers else ""
    bill = None
    pdf_path = None
    qr_data_uri = None
    whatsapp_url = None
    if selected_id:
        bill = billing.calculate_monthly_bill(
            selected_id, month, entries_rows, customers, products
        )
        if bill["deliveries"]:
            settings = _settings()
            upi_uri = billing.build_upi_uri(
                settings, month, bill["customer"], bill["grand_total"]
            )
            qr_data_uri, qr_stream = billing.generate_upi_qr(upi_uri)
            pdf_path = billing.generate_bill_pdf(
                bill["customer"],
                month,
                bill["summary_items"],
                bill["deliveries"],
                bill["grand_total"],
                settings,
                BASE_DIR,
                qr_stream,
            )
            if qr_stream:
                qr_stream.close()
            whatsapp_url = billing.build_whatsapp_url(
                bill["customer"], month, settings.get("dairy_name"),
                bill["summary_items"], bill["grand_total"],
            )
    return render_template(
        "bills.html",
        month=month,
        customers=available_customers,
        selected_customer_id=selected_id,
        bill=bill,
        pdf_filename=pdf_path.name if pdf_path else None,
        qr_data_uri=qr_data_uri,
        whatsapp_url=whatsapp_url,
        settings=_settings(),
        upi_missing=not bool(_settings().get("upi_id", "").strip()),
    )


@app.get("/bills/download/<month>/<filename>")
def download_bill(month, filename):
    if not _month_is_valid(month):
        abort(404)
    if not re.fullmatch(r"CUST-\d+_[A-Za-z0-9_-]+_\d{4}-\d{2}\.pdf", filename):
        abort(404)
    expected_suffix = f"_{month}.pdf"
    if not filename.endswith(expected_suffix):
        abort(404)
    folder = (BASE_DIR / "bills" / month).resolve()
    path = (folder / filename).resolve()
    if path.parent != folder or not path.is_file():
        abort(404)
    return send_from_directory(folder, filename, as_attachment=False)


@app.post("/bills/copy-pdf")
def copy_pdf():
    if not _local_request():
        abort(403)
    if os.name != "nt":
        return jsonify(error="PDF clipboard copy is available on Windows only."), 501
    month = request.form.get("month", "")
    filename = request.form.get("filename", "")
    if not _month_is_valid(month) or not re.fullmatch(
        rf"CUST-\d+_[A-Za-z0-9_-]+_{re.escape(month)}\.pdf", filename
    ):
        return jsonify(error="Invalid bill file."), 400
    path = (BASE_DIR / "bills" / month / filename).resolve()
    if path.parent != (BASE_DIR / "bills" / month).resolve() or not path.is_file():
        return jsonify(error="Bill PDF was not found. Generate the bill first."), 404
    escaped_path = str(path).replace("'", "''")
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", f"Set-Clipboard -Path '{escaped_path}'"],
            check=True,
            capture_output=True,
            text=True,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError) as error:
        return jsonify(error=f"Could not copy the PDF: {error}"), 500
    return jsonify(message="PDF copied! Now click Open WhatsApp and press Ctrl+V")


@app.post("/bills/open-folder/<month>")
def open_bills_folder(month):
    if not _local_request():
        abort(403)
    if not _month_is_valid(month):
        return jsonify(error="Invalid billing month."), 400
    folder = BASE_DIR / "bills" / month
    folder.mkdir(parents=True, exist_ok=True)
    if not hasattr(os, "startfile"):
        return jsonify(error="Opening the bills folder is available on Windows only."), 501
    try:
        os.startfile(str(folder))
    except OSError as error:
        return jsonify(error=f"Could not open the bills folder: {error}"), 500
    return jsonify(message="Bills folder opened.")


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
