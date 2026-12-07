"""Monthly bill calculation, payment helpers, and PDF invoice generation."""

import base64
import io
import re
from collections import defaultdict
from datetime import date
from pathlib import Path
from urllib.parse import quote, urlencode
from xml.sax.saxutils import escape

import qrcode
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    Image,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

import storage


def calculate_monthly_bill(customer_id, month, entries, customers, products):
    """Aggregate a customer's monthly entries by product and applied rate."""
    customer = next(
        (row for row in customers if row.get("id") == customer_id),
        None,
    )
    if customer is None:
        raise ValueError("Customer was not found.")
    product_by_id = {row["id"]: row for row in products}
    quantities = defaultdict(float)
    selected_entries = []
    prefix = f"{month}-"
    for row in entries:
        if row.get("customer_id") != customer_id or not row.get("date", "").startswith(prefix):
            continue
        product = product_by_id.get(row.get("product_id"))
        if product is None:
            continue
        try:
            quantity = float(row["quantity"])
            rate = float(row["rate_applied"])
        except (KeyError, TypeError, ValueError):
            raise ValueError("Stored delivery contains an invalid quantity or rate.") from None
        if quantity <= 0 or rate < 0:
            raise ValueError("Stored delivery contains an invalid quantity or rate.")
        key = (product["id"], rate)
        quantities[key] += quantity
        selected_entries.append((row, product, quantity, rate))

    summary_items = []
    for (product_id, rate), total_quantity in quantities.items():
        product = product_by_id[product_id]
        summary_items.append({
            "product_id": product_id,
            "product_name": product["name"],
            "unit": product.get("unit", ""),
            "total_qty": total_quantity,
            "rate_applied": rate,
            "line_total": round(total_quantity * rate, 2),
        })
    summary_items.sort(
        key=lambda item: (
            item["product_name"].casefold(),
            item["rate_applied"],
        )
    )
    deliveries = []
    for row, product, quantity, rate in sorted(
        selected_entries, key=lambda item: (item[0]["date"], item[1]["name"].casefold())
    ):
        deliveries.append({
            "date": row["date"],
            "product_id": product["id"],
            "product_name": product["name"],
            "quantity": quantity,
            "unit": product.get("unit", ""),
            "rate_applied": rate,
            "amount": round(quantity * rate, 2),
        })
    grand_total = round(sum(item["line_total"] for item in summary_items), 2)
    return {
        "customer": customer,
        "month": month,
        "summary_items": summary_items,
        "deliveries": deliveries,
        "grand_total": grand_total,
    }


def build_upi_uri(settings, month, customer, grand_total):
    """Create a fixed-amount UPI URI, or None when payment is not available."""
    upi_id = str(settings.get("upi_id", "")).strip()
    if not upi_id or grand_total <= 0:
        return None
    payee_name = (
        str(settings.get("upi_payee_name", "") or settings.get("dairy_name", "") or "DairyDiary")
        .strip()
    )
    customer_name = customer.get("name", "")
    query = urlencode(
        [
            ("pa", upi_id),
            ("pn", payee_name),
            ("am", f"{grand_total:.2f}"),
            ("cu", "INR"),
            ("tn", f"DairyDiary Bill {month} {customer_name}"[:45]),
        ],
        quote_via=quote,
    )
    return f"upi://pay?{query}"


def generate_upi_qr(upi_uri):
    """Return an HTML data URI and a fresh in-memory PNG stream."""
    if not upi_uri:
        return None, None
    image = qrcode.QRCode(box_size=8, border=2)
    image.add_data(upi_uri)
    image.make(fit=True)
    png = image.make_image(fill_color="black", back_color="white")
    stream = io.BytesIO()
    png.save(stream, format="PNG")
    png_bytes = stream.getvalue()
    stream.seek(0)
    data_uri = "data:image/png;base64," + base64.b64encode(png_bytes).decode("ascii")
    return data_uri, stream


def build_whatsapp_url(customer, month, dairy_name, summary_items, grand_total):
    """Build a WhatsApp deep link with a pre-filled monthly bill message."""
    try:
        phone = storage.normalize_phone(customer.get("phone", ""))
    except ValueError:
        return None
    if not phone:
        return None
    lines = [
        f"Hello {customer.get('name', '')},",
        f"Here is your DairyDiary bill for {month} from {dairy_name or 'DairyDiary'}:",
    ]
    for item in summary_items:
        lines.append(
            f"- {item['product_name']}: {item['total_qty']:g} {item['unit']} "
            f"@ Rs. {item['rate_applied']:.2f} = Rs. {item['line_total']:.2f}"
        )
    lines.extend([
        f"*Total Payable: Rs. {grand_total:.2f}*",
        "",
        "Please find the detailed PDF bill attached. You can scan the QR code inside "
        "the PDF to pay the exact amount via UPI.",
    ])
    return f"https://wa.me/91{phone}?text={quote(chr(10).join(lines))}"


def _pdf_safe(value):
    """Keep content printable by ReportLab's built-in Helvetica fonts."""
    return str(value if value is not None else "").encode("cp1252", "replace").decode("cp1252")


def generate_bill_pdf(
    customer,
    month,
    summary_items,
    deliveries,
    grand_total,
    settings,
    base_dir=None,
    qr_stream=None,
):
    """Generate and save a monthly invoice PDF, returning its absolute path."""
    root = Path(base_dir) if base_dir is not None else Path(__file__).resolve().parent
    bill_dir = root / "bills" / month
    bill_dir.mkdir(parents=True, exist_ok=True)
    safe_name = re.sub(r"[^A-Za-z0-9_-]+", "_", customer.get("name", "").strip()).strip("_")
    safe_name = safe_name or "customer"
    filename = f"{customer['id']}_{safe_name}_{month}.pdf"
    path = bill_dir / filename

    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name="InvoiceTitle",
        parent=styles["Heading2"],
        fontName="Helvetica-Bold",
        fontSize=13,
        leading=16,
        spaceBefore=8,
        spaceAfter=5,
    ))
    styles.add(ParagraphStyle(
        name="SmallRight",
        parent=styles["BodyText"],
        alignment=TA_RIGHT,
        fontSize=8,
        leading=10,
    ))
    styles.add(ParagraphStyle(
        name="SmallBody",
        parent=styles["BodyText"],
        fontSize=8,
        leading=10,
    ))
    story = [
        Paragraph(escape(_pdf_safe(settings.get("dairy_name") or "DairyDiary")), styles["Title"]),
        Paragraph("DairyDiary", styles["SmallBody"]),
        Paragraph(
            escape(_pdf_safe(
                f"Owner Phone: {settings.get('owner_phone') or 'Not provided'}  |  "
                f"UPI ID: {settings.get('upi_id') or 'Not configured'}"
            )),
            styles["SmallBody"],
        ),
        Paragraph(f"MONTHLY DAIRY BILL - {escape(month)}", styles["InvoiceTitle"]),
        Paragraph(f"Generated: {date.today().isoformat()}", styles["SmallBody"]),
        Spacer(1, 8),
    ]
    customer_details = [
        [Paragraph("<b>Customer</b>", styles["SmallBody"]),
         Paragraph(escape(_pdf_safe(customer.get("name", ""))), styles["SmallBody"])],
        [Paragraph("<b>Customer ID</b>", styles["SmallBody"]),
         Paragraph(escape(_pdf_safe(customer.get("id", ""))), styles["SmallBody"])],
        [Paragraph("<b>Phone</b>", styles["SmallBody"]),
         Paragraph(escape(_pdf_safe(customer.get("phone", "") or "Not provided")), styles["SmallBody"])],
        [Paragraph("<b>Address</b>", styles["SmallBody"]),
         Paragraph(escape(_pdf_safe(customer.get("address", "") or "Not provided")), styles["SmallBody"])],
    ]
    customer_box = Table(customer_details, colWidths=[1.0 * inch, 5.8 * inch])
    customer_box.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#edf3f0")),
        ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#b8c8bf")),
        ("INNERGRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#d3ddd7")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7),
        ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    story.extend([customer_box, Spacer(1, 12)])

    summary_data = [["Product", "Unit", "Total Qty", "Rate (Rs.)", "Amount (Rs.)"]]
    for item in summary_items:
        summary_data.append([
            _pdf_safe(item["product_name"]),
            _pdf_safe(item["unit"]),
            f"{item['total_qty']:g}",
            f"{item['rate_applied']:.2f}",
            f"{item['line_total']:.2f}",
        ])
    summary_data.append(["Grand Total", "", "", "", f"Rs. {grand_total:,.2f}"])
    summary_table = Table(
        summary_data,
        colWidths=[2.5 * inch, 0.65 * inch, 0.9 * inch, 1.0 * inch, 1.2 * inch],
        repeatRows=1,
    )
    summary_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#214f3d")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("ALIGN", (2, 1), (-1, -1), "RIGHT"),
        ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
        ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#eaf2ed")),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#c5d0ca")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.extend([summary_table, Spacer(1, 12)])

    payee_name = settings.get("upi_payee_name") or settings.get("dairy_name") or "DairyDiary"
    payment_text = (
        f"<b>Total Amount Payable: Rs. {grand_total:,.2f}</b><br/>"
        f"Payee: {escape(_pdf_safe(payee_name))}<br/>"
        f"UPI ID: {escape(_pdf_safe(settings.get('upi_id') or 'Not configured'))}<br/>"
        f"Billing Month: {escape(month)}<br/><br/>"
    )
    if settings.get("upi_id") and qr_stream:
        payment_text += (
            "Scan this QR code with GPay, PhonePe, Paytm, or any UPI app. "
            "The exact bill amount is pre-filled."
        )
        qr_image = Image(qr_stream, width=1.6 * inch, height=1.6 * inch)
    else:
        payment_text += "UPI payment is not configured. Please contact the dairy for payment details."
        qr_image = Paragraph("UPI QR unavailable", styles["SmallRight"])
    payment_table = Table(
        [[Paragraph(payment_text, styles["BodyText"]), qr_image]],
        colWidths=[5.0 * inch, 1.8 * inch],
    )
    payment_table.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#b8c8bf")),
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f5f8f6")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 9),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
    ]))
    story.extend([
        payment_table,
        Paragraph("Daily Delivery Log", styles["Heading3"]),
    ])
    log_data = [["Date", "Item", "Qty", "Rate (Rs.)", "Total (Rs.)"]]
    for item in deliveries:
        log_data.append([
            item["date"],
            _pdf_safe(item["product_name"]),
            f"{item['quantity']:g} {_pdf_safe(item['unit'])}",
            f"{item['rate_applied']:.2f}",
            f"{item['amount']:.2f}",
        ])
    log_table = Table(
        log_data,
        colWidths=[1.0 * inch, 2.7 * inch, 1.1 * inch, 1.0 * inch, 1.0 * inch],
        repeatRows=1,
    )
    log_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dce8e1")),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("ALIGN", (2, 1), (-1, -1), "RIGHT"),
        ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#c5d0ca")),
        ("FONTSIZE", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(log_table)
    document = SimpleDocTemplate(
        str(path),
        pagesize=A4,
        rightMargin=0.65 * inch,
        leftMargin=0.65 * inch,
        topMargin=0.55 * inch,
        bottomMargin=0.55 * inch,
        title=f"DairyDiary Bill {month} - {customer.get('name', '')}",
    )
    document.build(story)
    return path
