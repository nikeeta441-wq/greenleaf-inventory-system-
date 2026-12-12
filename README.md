# GreenLeaf Grocers: Inventory & Sales Management System

A Flask + SQLite web app that lets a grocery store manage products and stock, bill customers, and see what is
selling, what is running out and what is about to expire.

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python seed_data.py        # creates greenleaf.db: 56 products, 6 suppliers, 650 sales over 150 days
python app.py              # open http://127.0.0.1:5000
```

| Role    | Username | Password     | Can do |
|---------|----------|--------------|--------|
| Admin   | `admin`  | `admin123`   | everything: products, billing, reports, CSV import/export |
| Cashier | `ravi`, `meera` | `cashier123` | billing and their own recent bills only |

These are demo passwords for the seed data. Change them (and set a real `SECRET_KEY` environment variable) before any real use.

## What it does

- **Login with roles**: passwords hashed with `werkzeug.security`; admin and cashier see different menus and cashier requests to admin pages get a 403.
- **Products**: add, edit, delete, search, filter by category or stock status; CSV import (bad rows are skipped and reported) and export.
- **Billing**: pick products, set quantities and a discount; the total is calculated, stock is reduced automatically, the bill can be printed or downloaded as PDF or CSV.
- **Alerts**: low-stock (at or below reorder level) and near-expiry (within 15 days, including already expired) lists on the dashboard and reports page.
- **Reports** (pandas + matplotlib) with a date-range picker and a Revenue / Quantity switch: daily and monthly sales, top 10 products, category share, low stock, expiry, slow-moving products. Each table exports to CSV.
- **KPIs**: total revenue, average bill value, stock turnover, low-stock count, top category share.

## Project layout

```
app.py          app factory, money filter
database.py     SQLite connection per request, schema creation
schema.sql      tables, PK/FK, CHECK constraints, indexes
models.py       users, products, CSV import, billing transaction
routes.py       pages, role decorators, CSRF check, error pages
reports.py      pandas analysis + matplotlib charts
utils.py        validation, CSV helpers, PDF/CSV bill
seed_data.py    test data generator (fixed random seed)
templates/ static/    HTML + CSS
tests/          pytest suite (24 test cases, separate temp database)
docs/           ER diagram, test report, project report
```

## Database design

![ER diagram](docs/er_diagram.png)

Five tables in third normal form: product details live only in `products`, supplier details only in `suppliers`,
and a bill is split into `sales` (one row per bill) and `sale_items` (one row per product on the bill).
Constraints in the database itself: `quantity > 0`, `stock_qty >= 0`, `unit_price >= 0`, discount between 0 and 100,
role limited to admin/cashier, unique usernames and product names, and `ON DELETE RESTRICT` so a product that has
been sold cannot be deleted by accident.

Two small additions to the suggested columns: `sales.subtotal` and `sales.discount_pct` (so a bill can be reproduced exactly)
and `products.supplier_id` (so the low-stock report can show whom to call).

## Design decisions worth knowing

- **Billing is one transaction.** Stock checks, the bill rows and the stock deduction succeed or fail together. The stock update also has a `stock_qty >= ?` guard, so two cashiers cannot sell the last unit twice.
- **Prices come from the database, never from the browser**, so a tampered form cannot change a price.
- **Price is copied into `sale_items`** so changing a product's price later does not rewrite old bills.
- **Discount in reports**: a bill-level discount is shared across its lines, so product and category revenue add up to the bill totals.
- **Stock turnover** = units sold ÷ average stock, where average stock = current stock + units sold / 2 (we only store the current level, so stock is assumed to have fallen steadily).
- **Slow-moving** = in stock but 2 or fewer units sold in the last 30 days.
- Expired products cannot be billed.

## Tests

```bash
python -m pytest -v
```
24 test cases cover login and roles, bill totals and discount, stock deduction and rollback, negative/zero/non-numeric quantities,
overselling, invalid discount, expired items, product validation, CSV import, deletion rules and every report. Results: `docs/test_report.txt`.

## Screenshots

Add your own after running the app (the folder is ready): `docs/screenshots/` → login, dashboard, billing, reports.

## Known limitations / ideas for next steps

- No supplier or user management screens (suppliers and users are created by the seed script).
- No purchase/restock entry; stock is increased by editing the product.
- Money is stored as REAL rounded to 2 decimals, which is fine here; a production system would use integer paise.
- Bonus features not built: 7-day forecast, barcode input, email alerts, Docker.
