"""Fills the database with test data: 56 products, 6 suppliers, 3 users and ~650 sales over the last 150 days.

    python seed_data.py            # (re)creates greenleaf.db from scratch
Fixed random seed, so everyone who runs it gets the same data.
"""
import os
import random
import sys
from datetime import date, datetime, timedelta
import database, models

PRODUCTS = """Tomato 1kg|Fruits & Vegetables|40|perish
Onion 1kg|Fruits & Vegetables|35|perish
Potato 1kg|Fruits & Vegetables|30|perish
Banana (dozen)|Fruits & Vegetables|60|perish
Apple 1kg|Fruits & Vegetables|180|perish
Spinach Bunch|Fruits & Vegetables|25|perish
Green Chilli 250g|Fruits & Vegetables|20|perish
Lemon (6 pcs)|Fruits & Vegetables|30|perish
Full Cream Milk 1L|Dairy & Eggs|68|perish
Toned Milk 500ml|Dairy & Eggs|28|perish
Curd 400g|Dairy & Eggs|45|perish
Paneer 200g|Dairy & Eggs|90|perish
Butter 100g|Dairy & Eggs|58|perish
Eggs (tray of 12)|Dairy & Eggs|84|perish
Cheese Slices 200g|Dairy & Eggs|120|perish
Brown Bread|Bakery|45|perish
White Bread|Bakery|40|perish
Pav (pack of 6)|Bakery|30|perish
Rusk 200g|Bakery|50|shelf
Whole Wheat Atta 5kg|Staples|265|shelf
Basmati Rice 1kg|Staples|130|shelf
Toor Dal 1kg|Staples|165|shelf
Moong Dal 500g|Staples|85|shelf
Sugar 1kg|Staples|48|shelf
Iodised Salt 1kg|Staples|25|shelf
Sunflower Oil 1L|Staples|145|shelf
Mustard Oil 1L|Staples|170|shelf
Chana 500g|Staples|70|shelf
Turmeric Powder 200g|Staples|55|shelf
Red Chilli Powder 200g|Staples|75|shelf
Potato Chips 90g|Snacks & Biscuits|30|shelf
Namkeen Mixture 200g|Snacks & Biscuits|55|shelf
Cream Biscuits 100g|Snacks & Biscuits|20|shelf
Glucose Biscuits 250g|Snacks & Biscuits|35|shelf
Instant Noodles (pack of 4)|Snacks & Biscuits|56|shelf
Roasted Peanuts 200g|Snacks & Biscuits|40|shelf
Dark Chocolate Bar|Snacks & Biscuits|90|shelf
Tea Leaves 250g|Beverages|120|shelf
Instant Coffee 100g|Beverages|290|shelf
Orange Juice 1L|Beverages|110|perish
Cold Drink 750ml|Beverages|40|shelf
Mineral Water 1L|Beverages|20|shelf
Lassi 200ml|Beverages|25|perish
Dishwash Liquid 500ml|Household|110|shelf
Laundry Detergent 1kg|Household|190|shelf
Floor Cleaner 1L|Household|175|shelf
Toilet Cleaner 500ml|Household|95|shelf
Garbage Bags (pack)|Household|60|shelf
Matchbox (pack of 10)|Household|20|shelf
Bath Soap (pack of 3)|Personal Care|120|shelf
Shampoo 180ml|Personal Care|165|shelf
Toothpaste 150g|Personal Care|95|shelf
Toothbrush|Personal Care|40|shelf
Hand Wash 250ml|Personal Care|85|shelf
Face Wash 100ml|Personal Care|140|shelf
Hair Oil 200ml|Personal Care|98|shelf"""

SUPPLIERS = [("Sharma Fresh Farms", "9810011001", "orders@sharmafresh.example"),
             ("Delhi Dairy Co-op", "9810011002", "supply@delhidairy.example"),
             ("Annapurna Wholesale", "9810011003", "sales@annapurna.example"),
             ("City Bakers Supply", "9810011004", "hello@citybakers.example"),
             ("Metro Household Traders", "9810011005", "trade@metrohh.example"),
             ("Glow Personal Care Dist.", "9810011006", "dist@glowpc.example")]
SUPPLIER_OF = {"Fruits & Vegetables": 0, "Dairy & Eggs": 1, "Staples": 2, "Snacks & Biscuits": 2, "Beverages": 2,
               "Bakery": 3, "Household": 4, "Personal Care": 5}


def seed(path, n_sales=650):
    rnd = random.Random(7)
    today = date.today()
    if os.path.exists(path):
        os.remove(path)
    database.init_db(path)
    db = database.connect(path)
    models.create_user(db, "admin", "admin123", "admin")
    models.create_user(db, "ravi", "cashier123", "cashier")
    models.create_user(db, "meera", "cashier123", "cashier")
    for s in SUPPLIERS:
        db.execute("INSERT INTO suppliers (name, phone, email) VALUES (?, ?, ?)", s)

    rows = [line.split("|") for line in PRODUCTS.splitlines()]
    for name, cat, price, kind in rows:
        perish = kind == "perish"
        reorder = rnd.randint(12, 30) if perish else rnd.randint(8, 25)
        expiry = today + timedelta(days=rnd.randint(4, 25) if perish else rnd.randint(90, 420))
        db.execute("INSERT INTO products (name, category, unit_price, stock_qty, reorder_level, expiry_date, supplier_id)"
                   " VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (name, cat, float(price), rnd.randint(35, 210), reorder, expiry.isoformat(), SUPPLIER_OF[cat] + 1))
    db.commit()

    ids = [r[0] for r in db.execute("SELECT product_id FROM products")]
    prices = dict(db.execute("SELECT product_id, unit_price FROM products").fetchall())
    # a few products sell very well, most sell moderately, 7 barely move in the last 30 days
    weight = {i: rnd.paretovariate(2.2) for i in ids}
    slow = set(rnd.sample(ids, 7))
    users = [1, 2, 3]

    for _ in range(n_sales):
        d = today - timedelta(days=rnd.randint(0, 149))
        if d.weekday() >= 5 and rnd.random() < 0.4:      # weekends are busier: roll again
            d = today - timedelta(days=rnd.randint(0, 149))
        recent = (today - d).days < 30
        pool = [i for i in ids if not (i in slow and recent)]
        picks = set(rnd.choices(pool, [weight[i] for i in pool], k=rnd.randint(1, 6)))
        lines = [(i, rnd.randint(1, 3 if prices[i] > 150 else 5), prices[i]) for i in picks]
        subtotal = round(sum(q * p for _, q, p in lines), 2)
        disc = rnd.choices([0, 5, 10], [80, 14, 6])[0]
        t = datetime.combine(d, datetime.min.time()) + timedelta(seconds=rnd.randint(8 * 3600, 21 * 3600))
        cur = db.execute("INSERT INTO sales (sale_date, sale_time, user_id, subtotal, discount_pct, total_amount)"
                         " VALUES (?, ?, ?, ?, ?, ?)",
                         (d.isoformat(), t.strftime("%H:%M:%S"), rnd.choice(users), subtotal, disc, round(subtotal * (1 - disc / 100), 2)))
        db.executemany("INSERT INTO sale_items (sale_id, product_id, quantity, price) VALUES (?, ?, ?, ?)",
                       [(cur.lastrowid, i, q, p) for i, q, p in lines])

    # make the alerts interesting: 8 products below reorder level, 6 close to expiry, 1 already expired
    for pid in rnd.sample(ids, 8):
        db.execute("UPDATE products SET stock_qty = ? WHERE product_id = ?", (rnd.randint(0, 6), pid))
    for pid in rnd.sample(ids, 6):
        db.execute("UPDATE products SET expiry_date = ? WHERE product_id = ?",
                   ((today + timedelta(days=rnd.randint(1, 12))).isoformat(), pid))
    db.execute("UPDATE products SET expiry_date = ? WHERE product_id = ?", ((today - timedelta(days=2)).isoformat(), ids[17]))
    db.commit()
    count = db.execute("SELECT (SELECT COUNT(*) FROM products), (SELECT COUNT(*) FROM sales)").fetchone()
    db.close()
    return count


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "greenleaf.db")
    p, s = seed(target)
    print(f"Created {target} with {p} products and {s} sales.")
    print("Logins ->  admin / admin123   |   ravi / cashier123   |   meera / cashier123")
