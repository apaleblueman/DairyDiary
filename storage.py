"""CSV-backed local storage for DairyDiary."""

import csv
import math
import re
import shutil
import tempfile
from datetime import date, datetime
from pathlib import Path


HEADERS = {
    "settings": ["dairy_name", "owner_phone", "upi_id", "upi_payee_name", "currency"],
    "customers": ["id", "name", "phone", "address", "active"],
    "products": ["id", "name", "unit", "default_rate", "active"],
    "entries": ["date", "customer_id", "product_id", "quantity", "rate_applied"],
}
ID_PREFIXES = {"customers": "CUST", "products": "PROD"}


def _base(base_dir=None):
    return Path(base_dir) if base_dir is not None else Path(__file__).resolve().parent


def _data_dir(base_dir=None):
    return _base(base_dir) / "data"


def _csv_path(name, base_dir=None):
    if name not in HEADERS:
        raise ValueError(f"Unknown storage table: {name}")
    return _data_dir(base_dir) / f"{name}.csv"


def init_storage(base_dir=None):
    """Create app folders and initialize any missing CSV files."""
    root = _base(base_dir)
    data_dir = root / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    (root / "backups").mkdir(parents=True, exist_ok=True)
    (root / "bills").mkdir(parents=True, exist_ok=True)
    for name, headers in HEADERS.items():
        path = data_dir / f"{name}.csv"
        if not path.exists():
            with path.open("w", encoding="utf-8", newline="") as file:
                writer = csv.DictWriter(file, fieldnames=headers)
                writer.writeheader()
                if name == "settings":
                    writer.writerow({
                        "dairy_name": "DairyDiary",
                        "owner_phone": "",
                        "upi_id": "",
                        "upi_payee_name": "",
                        "currency": "INR",
                    })
        elif name == "settings":
            with path.open("r", encoding="utf-8", newline="") as file:
                has_settings = next(csv.DictReader(file), None) is not None
            if not has_settings:
                with path.open("w", encoding="utf-8", newline="") as file:
                    writer = csv.DictWriter(file, fieldnames=headers)
                    writer.writeheader()
                    writer.writerow({
                        "dairy_name": "DairyDiary",
                        "owner_phone": "",
                        "upi_id": "",
                        "upi_payee_name": "",
                        "currency": "INR",
                    })


def _write_rows(path, headers, rows):
    """Replace a CSV atomically so an interrupted write does not truncate it."""
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            newline="",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as file:
            temporary_path = Path(file.name)
            writer = csv.DictWriter(file, fieldnames=headers, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
        temporary_path.replace(path)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def read_csv(name, base_dir=None):
    init_storage(base_dir)
    path = _csv_path(name, base_dir)
    with path.open("r", encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def _backup_data(base_dir=None):
    root = _base(base_dir)
    data_dir = root / "data"
    if not data_dir.exists():
        return None
    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    backups_dir = root / "backups"
    backups_dir.mkdir(parents=True, exist_ok=True)
    target = backups_dir / timestamp
    suffix = 1
    while target.exists():
        target = backups_dir / f"{timestamp}_{suffix}"
        suffix += 1
    target.mkdir()
    copied = False
    for source in sorted(data_dir.glob("*.csv")):
        if source.is_file():
            shutil.copy2(source, target / source.name)
            copied = True
    if not copied:
        target.rmdir()
        return None
    return target


def create_backup(base_dir=None):
    """Create a unique, timestamped snapshot of all current data CSV files."""
    init_storage(base_dir)
    return _backup_data(base_dir)


def write_csv(name, rows, base_dir=None, *, backup=True):
    init_storage(base_dir)
    path = _csv_path(name, base_dir)
    if backup:
        _backup_data(base_dir)
    _write_rows(path, HEADERS[name], rows)


def normalize_phone(phone):
    """Normalize an Indian mobile number to ten digits, preserving blank values."""
    value = str(phone or "").strip()
    if not value:
        return ""
    compact = re.sub(r"[\s-]", "", value)
    if compact.startswith("+91"):
        compact = compact[3:]
    elif compact.startswith("0"):
        compact = compact[1:]
    if not compact.isdigit() or len(compact) != 10:
        raise ValueError("Phone number must be blank or a valid 10-digit Indian mobile number.")
    return compact


def _finite_number(value, label):
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{label} must be a valid number.") from None
    if not math.isfinite(number):
        raise ValueError(f"{label} must be a valid finite number.")
    return number


def _validate_iso_date(value):
    try:
        parsed = date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValueError("Date must use the YYYY-MM-DD format.") from None
    if parsed.isoformat() != value:
        raise ValueError("Date must use the YYYY-MM-DD format.")


def save_entries(target_date, submitted_entries, base_dir=None):
    """Replace all entries for one day after validating the complete submission."""
    init_storage(base_dir)
    _validate_iso_date(target_date)
    customer_ids = {row["id"] for row in read_csv("customers", base_dir)}
    product_ids = {row["id"] for row in read_csv("products", base_dir)}
    normalized = []
    for submitted in submitted_entries:
        quantity_value = submitted.get("quantity", "")
        if quantity_value is None or str(quantity_value).strip() == "":
            continue
        quantity = _finite_number(quantity_value, "Quantity")
        rate = _finite_number(submitted.get("rate_applied", ""), "Rate")
        if quantity < 0:
            raise ValueError("Quantity cannot be negative.")
        if rate < 0:
            raise ValueError("Rate cannot be negative.")
        if quantity == 0:
            continue
        customer_id = str(submitted.get("customer_id", "")).strip()
        product_id = str(submitted.get("product_id", "")).strip()
        if not customer_id or not product_id:
            raise ValueError("Every delivery must include a customer and product.")
        if customer_id not in customer_ids:
            raise ValueError(f"Unknown customer ID: {customer_id}")
        if product_id not in product_ids:
            raise ValueError(f"Unknown product ID: {product_id}")
        normalized.append({
            "date": target_date,
            "customer_id": customer_id,
            "product_id": product_id,
            "quantity": f"{quantity:g}",
            "rate_applied": f"{rate:.2f}",
        })

    existing = read_csv("entries", base_dir)
    replacement = [row for row in existing if row.get("date") != target_date]
    replacement.extend(normalized)
    _backup_data(base_dir)
    path = _csv_path("entries", base_dir)
    _write_rows(path, HEADERS["entries"], replacement)


def get_settings(base_dir=None):
    rows = read_csv("settings", base_dir)
    return rows[0] if rows else {
        "dairy_name": "DairyDiary",
        "owner_phone": "",
        "upi_id": "",
        "upi_payee_name": "",
        "currency": "INR",
    }


def save_settings(settings, base_dir=None):
    values = get_settings(base_dir)
    values.update({key: str(value or "").strip() for key, value in settings.items()})
    values["dairy_name"] = values.get("dairy_name") or "DairyDiary"
    values["currency"] = values.get("currency") or "INR"
    values["owner_phone"] = normalize_phone(values.get("owner_phone", ""))
    write_csv("settings", [values], base_dir)


def next_id(table, base_dir=None):
    if table not in ID_PREFIXES:
        raise ValueError(f"IDs are not supported for table: {table}")
    prefix = ID_PREFIXES[table]
    highest = 0
    for row in read_csv(table, base_dir):
        match = re.fullmatch(rf"{prefix}-(\d+)", row.get("id", ""))
        if match:
            highest = max(highest, int(match.group(1)))
    return f"{prefix}-{highest + 1:03d}"


def get_customer(customer_id, base_dir=None):
    return next(
        (row for row in read_csv("customers", base_dir) if row["id"] == customer_id),
        None,
    )


def get_product(product_id, base_dir=None):
    return next(
        (row for row in read_csv("products", base_dir) if row["id"] == product_id),
        None,
    )


def save_customer(customer, base_dir=None):
    rows = read_csv("customers", base_dir)
    customer_id = str(customer.get("id", "")).strip() or next_id("customers", base_dir)
    name = str(customer.get("name", "")).strip()
    if not name:
        raise ValueError("Customer name is required.")
    phone = normalize_phone(customer.get("phone", ""))
    replacement = {
        "id": customer_id,
        "name": name,
        "phone": phone,
        "address": str(customer.get("address", "")).strip(),
        "active": "false" if str(customer.get("active", "true")).lower() == "false" else "true",
    }
    if any(row["id"] == customer_id for row in rows):
        rows = [replacement if row["id"] == customer_id else row for row in rows]
    else:
        rows.append(replacement)
    write_csv("customers", rows, base_dir)
    return replacement


def save_product(product, base_dir=None):
    rows = read_csv("products", base_dir)
    product_id = str(product.get("id", "")).strip() or next_id("products", base_dir)
    name = str(product.get("name", "")).strip()
    unit = str(product.get("unit", "")).strip()
    if not name or not unit:
        raise ValueError("Product name and unit are required.")
    duplicate = any(
        row["name"].casefold() == name.casefold() and row["id"] != product_id
        for row in rows
    )
    if duplicate:
        raise ValueError("A product with this name already exists.")
    rate = _finite_number(product.get("default_rate", ""), "Default rate")
    if rate < 0:
        raise ValueError("Default rate cannot be negative.")
    replacement = {
        "id": product_id,
        "name": name,
        "unit": unit,
        "default_rate": f"{rate:.2f}",
        "active": "false" if str(product.get("active", "true")).lower() == "false" else "true",
    }
    if any(row["id"] == product_id for row in rows):
        rows = [replacement if row["id"] == product_id else row for row in rows]
    else:
        rows.append(replacement)
    write_csv("products", rows, base_dir)
    return replacement
