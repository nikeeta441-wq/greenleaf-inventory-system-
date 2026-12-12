"""Validation helpers, CSV helpers and bill export (PDF / CSV)."""
import csv
import io
from datetime import datetime, date


class ValidationError(ValueError):
    """Raised with a friendly message (or several, joined) that is safe to show the user."""

    def __init__(self, messages):
        self.messages = [messages] if isinstance(messages, str) else list(messages)
        super().__init__(" ".join(self.messages))


class BillingError(ValidationError):
    pass


def parse_date(text, label="Date"):
    """Return 'YYYY-MM-DD' or raise ValidationError. Empty text -> None."""
    text = (text or "").strip()
    if not text:
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%d").date().isoformat()
    except ValueError:
        raise ValidationError(f"{label} '{text}' is not a valid date. Use YYYY-MM-DD, e.g. 2026-03-25.")


def to_int(value, label):
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        raise ValidationError(f"{label} must be a number.")
    if number != int(number):
        raise ValidationError(f"{label} must be a whole number.")
    return int(number)


def validate_product(data):
    """Check one product dict (from a form or a CSV row). Returns a clean dict."""
    errors, clean = [], {}
    name = (data.get("name") or "").strip()
    category = (data.get("category") or "").strip()
    if not name:
        errors.append("Product name is required.")
    elif len(name) > 80:
        errors.append("Product name is too long (max 80 characters).")
    if not category:
        errors.append("Category is required.")
    clean["name"], clean["category"] = name, category

    try:
        price = float(str(data.get("unit_price", "")).strip())
        if price < 0 or price > 1_000_000:
            errors.append("Unit price must be between 0 and 10,00,000.")
        clean["unit_price"] = round(price, 2)
    except ValueError:
        errors.append("Unit price must be a number.")

    for field, label, default in (("stock_qty", "Stock quantity", 0), ("reorder_level", "Reorder level", 10)):
        raw = data.get(field)
        if raw is None or str(raw).strip() == "":
            clean[field] = default
            continue
        try:
            value = to_int(raw, label)
            if value < 0:
                errors.append(f"{label} cannot be negative.")
            clean[field] = value
        except ValidationError as e:
            errors.extend(e.messages)

    try:
        clean["expiry_date"] = parse_date(data.get("expiry_date"), "Expiry date")
    except ValidationError as e:
        errors.extend(e.messages)

    sup = data.get("supplier_id")
    clean["supplier_id"] = int(sup) if str(sup or "").strip().isdigit() else None
    if errors:
        raise ValidationError(errors)
    return clean


def rows_to_csv(rows, columns):
    """List of dicts/Rows -> CSV text."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(columns)
    for r in rows:
        writer.writerow([r[c] for c in columns])
    return buf.getvalue()


def df_to_csv(df):
    return df.to_csv(index=False)


def bill_number(sale_id):
    return f"GL-{int(sale_id):06d}"


def bill_csv(sale, items):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Bill", bill_number(sale["sale_id"])])
    w.writerow(["Date", f'{sale["sale_date"]} {sale["sale_time"]}'])
    w.writerow([])
    w.writerow(["Product", "Qty", "Price", "Amount"])
    for i in items:
        w.writerow([i["name"], i["quantity"], f'{i["price"]:.2f}', f'{i["quantity"] * i["price"]:.2f}'])
    w.writerow([])
    w.writerow(["Subtotal", "", "", f'{sale["subtotal"]:.2f}'])
    w.writerow([f'Discount {sale["discount_pct"]:g}%', "", "", f'-{sale["subtotal"] - sale["total_amount"]:.2f}'])
    w.writerow(["TOTAL", "", "", f'{sale["total_amount"]:.2f}'])
    return buf.getvalue()


def bill_pdf(sale, items, cashier):
    """A small receipt-style PDF made with reportlab."""
    from reportlab.lib.pagesizes import A5
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A5)
    width, height = A5
    y = height - 50
    c.setFont("Helvetica-Bold", 18)
    c.drawString(40, y, "GreenLeaf Grocers")
    c.setFont("Helvetica", 9)
    y -= 16
    c.drawString(40, y, f'Bill {bill_number(sale["sale_id"])}   |   {sale["sale_date"]} {sale["sale_time"]}   |   Cashier: {cashier}')
    y -= 12
    c.line(40, y, width - 40, y)
    y -= 18
    c.setFont("Helvetica-Bold", 9)
    c.drawString(40, y, "Item"); c.drawRightString(270, y, "Qty"); c.drawRightString(330, y, "Price"); c.drawRightString(width - 40, y, "Amount")
    c.setFont("Helvetica", 9)
    for i in items:
        y -= 15
        if y < 90:
            c.showPage(); y = height - 50; c.setFont("Helvetica", 9)
        c.drawString(40, y, i["name"][:34])
        c.drawRightString(270, y, str(i["quantity"]))
        c.drawRightString(330, y, f'{i["price"]:.2f}')
        c.drawRightString(width - 40, y, f'{i["quantity"] * i["price"]:.2f}')
    y -= 10
    c.line(40, y, width - 40, y)
    y -= 16
    c.drawRightString(330, y, "Subtotal"); c.drawRightString(width - 40, y, f'{sale["subtotal"]:.2f}')
    y -= 14
    c.drawRightString(330, y, f'Discount ({sale["discount_pct"]:g}%)')
    c.drawRightString(width - 40, y, f'-{sale["subtotal"] - sale["total_amount"]:.2f}')
    y -= 18
    c.setFont("Helvetica-Bold", 12)
    c.drawRightString(330, y, "TOTAL (Rs)"); c.drawRightString(width - 40, y, f'{sale["total_amount"]:.2f}')
    y -= 30
    c.setFont("Helvetica-Oblique", 9)
    c.drawString(40, y, "Thank you for shopping with us!")
    c.save()
    return buf.getvalue()


def today_iso():
    return date.today().isoformat()
