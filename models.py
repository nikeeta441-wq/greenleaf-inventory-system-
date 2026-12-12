"""All database reads/writes for users, products and billing."""
import csv
import io
import sqlite3
from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash
from utils import ValidationError, BillingError, validate_product, today_iso


# ---------- users ----------
def create_user(db, username, password, role):
    db.execute("INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
               (username.strip(), generate_password_hash(password), role))
    db.commit()


def authenticate(db, username, password):
    row = db.execute("SELECT * FROM users WHERE username = ?", ((username or "").strip(),)).fetchone()
    if row and check_password_hash(row["password_hash"], password or ""):
        return row
    return None


# ---------- products ----------
def list_products(db, q="", category="", status=""):
    sql, args = "SELECT p.*, s.name AS supplier FROM products p LEFT JOIN suppliers s USING (supplier_id) WHERE 1=1", []
    if q:
        sql += " AND (p.name LIKE ? OR p.category LIKE ?)"
        args += [f"%{q}%", f"%{q}%"]
    if category:
        sql += " AND p.category = ?"
        args.append(category)
    if status == "low":
        sql += " AND p.stock_qty <= p.reorder_level"
    elif status == "out":
        sql += " AND p.stock_qty = 0"
    return db.execute(sql + " ORDER BY p.category, p.name", args).fetchall()


def get_product(db, product_id):
    return db.execute("SELECT * FROM products WHERE product_id = ?", (product_id,)).fetchone()


def categories(db):
    return [r[0] for r in db.execute("SELECT DISTINCT category FROM products ORDER BY category")]


def suppliers(db):
    return db.execute("SELECT * FROM suppliers ORDER BY name").fetchall()


def add_product(db, data):
    p = validate_product(data)
    try:
        cur = db.execute(
            "INSERT INTO products (name, category, unit_price, stock_qty, reorder_level, expiry_date, supplier_id)"
            " VALUES (:name, :category, :unit_price, :stock_qty, :reorder_level, :expiry_date, :supplier_id)", p)
        db.commit()
    except sqlite3.IntegrityError:
        raise ValidationError(f"A product named '{p['name']}' already exists.")
    return cur.lastrowid


def update_product(db, product_id, data):
    p = validate_product(data)
    p["id"] = product_id
    try:
        db.execute("UPDATE products SET name=:name, category=:category, unit_price=:unit_price, stock_qty=:stock_qty,"
                   " reorder_level=:reorder_level, expiry_date=:expiry_date, supplier_id=:supplier_id"
                   " WHERE product_id=:id", p)
        db.commit()
    except sqlite3.IntegrityError:
        raise ValidationError(f"Another product is already named '{p['name']}'.")


def delete_product(db, product_id):
    try:
        db.execute("DELETE FROM products WHERE product_id = ?", (product_id,))
        db.commit()
    except sqlite3.IntegrityError:
        db.rollback()
        raise ValidationError("This product appears in past bills, so it cannot be deleted. "
                              "Set its stock to 0 instead to keep the sales history intact.")


def import_products_csv(db, text):
    """Returns (added, errors). A bad row never stops the rest of the file."""
    reader = csv.DictReader(io.StringIO(text))
    needed = {"name", "category", "unit_price"}
    if not reader.fieldnames or not needed.issubset({h.strip().lower() for h in reader.fieldnames}):
        raise ValidationError("CSV must have at least these columns: name, category, unit_price "
                              "(optional: stock_qty, reorder_level, expiry_date).")
    added, errors = 0, []
    for line_no, row in enumerate(reader, start=2):
        row = {(k or "").strip().lower(): v for k, v in row.items()}
        try:
            add_product(db, row)
            added += 1
        except ValidationError as e:
            errors.append(f"Row {line_no}: {' '.join(e.messages)}")
    return added, errors


# ---------- billing ----------
def create_bill(db, user_id, lines, discount_pct=0, now=None):
    """Create a bill and reduce stock in ONE transaction.

    lines: list of (product_id, quantity). If anything is wrong nothing is saved.
    Prices always come from the database, never from the browser.
    """
    now = now or datetime.now()
    try:
        discount = float(str(discount_pct).strip() or 0)
    except ValueError:
        raise BillingError("Discount must be a number between 0 and 100.")
    if not 0 <= discount <= 100:
        raise BillingError("Discount must be between 0 and 100 percent.")

    wanted = {}
    for pid, qty in lines:
        try:
            pid, qty = int(pid), float(qty)
        except (TypeError, ValueError):
            raise BillingError("Each item needs a valid product and a whole-number quantity.")
        if qty != int(qty):
            raise BillingError("Quantity must be a whole number.")
        if qty <= 0:
            raise BillingError("Quantity must be at least 1.")
        wanted[pid] = wanted.get(pid, 0) + int(qty)      # same product on two lines -> merged
    if not wanted:
        raise BillingError("Add at least one item to the bill.")

    try:
        with db:                                          # commits on success, rolls back on any error
            priced, subtotal = [], 0.0
            for pid, qty in wanted.items():
                p = get_product(db, pid)
                if p is None:
                    raise BillingError("One of the products on this bill no longer exists.")
                if p["expiry_date"] and p["expiry_date"] < today_iso():
                    raise BillingError(f"{p['name']} expired on {p['expiry_date']} and cannot be sold.")
                if qty > p["stock_qty"]:
                    raise BillingError(f"Only {p['stock_qty']} of {p['name']} in stock (you asked for {qty}).")
                priced.append((pid, qty, p["unit_price"]))
                subtotal += qty * p["unit_price"]
            subtotal = round(subtotal, 2)
            total = round(subtotal * (1 - discount / 100), 2)
            cur = db.execute("INSERT INTO sales (sale_date, sale_time, user_id, subtotal, discount_pct, total_amount)"
                             " VALUES (?, ?, ?, ?, ?, ?)",
                             (now.strftime("%Y-%m-%d"), now.strftime("%H:%M:%S"), user_id, subtotal, discount, total))
            sale_id = cur.lastrowid
            for pid, qty, price in priced:
                db.execute("INSERT INTO sale_items (sale_id, product_id, quantity, price) VALUES (?, ?, ?, ?)",
                           (sale_id, pid, qty, price))
                # the "AND stock_qty >= ?" guard stops two cashiers from selling the last unit twice
                moved = db.execute("UPDATE products SET stock_qty = stock_qty - ? WHERE product_id = ? AND stock_qty >= ?",
                                   (qty, pid, qty)).rowcount
                if moved != 1:
                    raise BillingError("Stock changed while billing. Please check the quantities and try again.")
    except sqlite3.Error:
        raise BillingError("Could not save the bill because of a database problem. Nothing was changed.")
    return sale_id


def get_bill(db, sale_id):
    sale = db.execute("SELECT s.*, u.username FROM sales s JOIN users u USING (user_id) WHERE sale_id = ?",
                      (sale_id,)).fetchone()
    if sale is None:
        return None, []
    items = db.execute("SELECT si.*, p.name FROM sale_items si JOIN products p USING (product_id) WHERE sale_id = ?",
                       (sale_id,)).fetchall()
    return sale, items


def recent_bills(db, limit=8, user_id=None):
    sql = "SELECT sale_id, sale_date, sale_time, total_amount FROM sales"
    args = []
    if user_id:
        sql += " WHERE user_id = ?"
        args.append(user_id)
    return db.execute(sql + " ORDER BY sale_id DESC LIMIT ?", args + [limit]).fetchall()
