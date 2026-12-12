from datetime import date, timedelta
import pytest
import models, reports
from utils import ValidationError, BillingError, validate_product
from tests.conftest import login, stock


def pid(db, name):
    return db.execute("SELECT product_id FROM products WHERE name = ?", (name,)).fetchone()[0]


# ---------- login & roles ----------
def test_login_works_and_wrong_password_is_rejected(app):
    c = app.test_client()
    assert b"Wrong username or password" in login(c, "boss", "nope").data
    assert b"Hello, boss" in login(c, "boss", "secret123").data


def test_passwords_are_stored_hashed(db):
    h = db.execute("SELECT password_hash FROM users WHERE username='boss'").fetchone()[0]
    assert "secret123" not in h and h.startswith(("scrypt:", "pbkdf2:"))


def test_cashier_cannot_open_admin_pages(cashier):
    assert cashier.get("/products").status_code == 403
    assert cashier.get("/reports").status_code == 403
    assert cashier.post("/products/new", data={"name": "X"}).status_code == 403
    assert cashier.get("/billing").status_code == 200


def test_anonymous_user_is_sent_to_login(app):
    r = app.test_client().get("/billing")
    assert r.status_code == 302 and "/login" in r.headers["Location"]


# ---------- billing ----------
def test_bill_total_discount_and_stock_deduction(db):
    sid = models.create_bill(db, 2, [(pid(db, "Milk 1L"), 2), (pid(db, "Rice 1kg"), 1)], discount_pct=10)
    sale, items = models.get_bill(db, sid)
    assert sale["subtotal"] == 220.0 and sale["total_amount"] == 198.0 and len(items) == 2
    assert stock(db, "Milk 1L") == 18 and stock(db, "Rice 1kg") == 49


def test_cannot_sell_more_than_stock_and_nothing_is_saved(db):
    with pytest.raises(BillingError, match="Only 3 of Soap"):
        models.create_bill(db, 2, [(pid(db, "Rice 1kg"), 1), (pid(db, "Soap"), 4)])
    assert stock(db, "Rice 1kg") == 50                      # first line was rolled back too
    assert db.execute("SELECT COUNT(*) FROM sales").fetchone()[0] == 0


@pytest.mark.parametrize("qty", [-1, 0, "abc", 1.5])
def test_bad_quantities_are_rejected(db, qty):
    with pytest.raises(BillingError):
        models.create_bill(db, 2, [(pid(db, "Milk 1L"), qty)])
    assert stock(db, "Milk 1L") == 20


@pytest.mark.parametrize("disc", [-5, 101, "lots"])
def test_bad_discount_rejected(db, disc):
    with pytest.raises(BillingError):
        models.create_bill(db, 2, [(pid(db, "Milk 1L"), 1)], discount_pct=disc)


def test_empty_bill_and_expired_product_rejected(db):
    with pytest.raises(BillingError, match="at least one item"):
        models.create_bill(db, 2, [])
    with pytest.raises(BillingError, match="expired"):
        models.create_bill(db, 2, [(pid(db, "Old Curd"), 1)])


def test_same_product_on_two_lines_is_merged(db):
    p = pid(db, "Milk 1L")
    sid = models.create_bill(db, 2, [(p, 2), (p, 3)])
    _, items = models.get_bill(db, sid)
    assert len(items) == 1 and items[0]["quantity"] == 5 and stock(db, "Milk 1L") == 15


def test_billing_through_the_web_form(cashier, db):
    p = pid(db, "Rice 1kg")
    r = cashier.post("/billing", data={"product_id": [p], "quantity": ["2"], "discount": "0"}, follow_redirects=True)
    assert b"Bill saved" in r.data and stock(db, "Rice 1kg") == 48
    bad = cashier.post("/billing", data={"product_id": [p], "quantity": ["999"], "discount": "0"})
    assert b"Only 48 of Rice 1kg" in bad.data


# ---------- products ----------
def test_product_validation_messages():
    with pytest.raises(ValidationError) as e:
        validate_product({"name": "", "category": "X", "unit_price": "-4", "stock_qty": "-2", "expiry_date": "31-02-2026"})
    text = " ".join(e.value.messages)
    assert "name is required" in text and "Unit price" in text and "cannot be negative" in text and "not a valid date" in text


def test_add_edit_search_delete_product(admin, db):
    form = {"name": "Honey 250g", "category": "Staples", "unit_price": "180", "stock_qty": "12", "reorder_level": "4", "expiry_date": ""}
    assert b"Product added" in admin.post("/products/new", data=form, follow_redirects=True).data
    assert b"already exists" in admin.post("/products/new", data=form).data
    assert b"Honey 250g" in admin.get("/products?q=honey").data
    p = pid(db, "Honey 250g")
    admin.post(f"/products/{p}/edit", data={**form, "unit_price": "190"})
    assert db.execute("SELECT unit_price FROM products WHERE product_id=?", (p,)).fetchone()[0] == 190
    assert b"Product deleted" in admin.post(f"/products/{p}/delete", follow_redirects=True).data


def test_product_with_sales_history_cannot_be_deleted(admin, db):
    p = pid(db, "Milk 1L")
    models.create_bill(db, 2, [(p, 1)])
    assert b"cannot be deleted" in admin.post(f"/products/{p}/delete", follow_redirects=True).data
    assert models.get_product(db, p) is not None


def test_csv_import_skips_bad_rows_but_keeps_good_ones(db):
    csv_text = ("name,category,unit_price,stock_qty,reorder_level,expiry_date\n"
                "Jam 200g,Staples,95,10,3,2027-01-01\n"
                "Bad Price,Staples,abc,5,2,\n"
                "Rice 1kg,Staples,100,5,2,\n"          # duplicate name
                "Bad Date,Staples,10,5,2,2026-13-45\n")
    added, errors = models.import_products_csv(db, csv_text)
    assert added == 1 and len(errors) == 3
    with pytest.raises(ValidationError):
        models.import_products_csv(db, "foo,bar\n1,2\n")


# ---------- reports ----------
def test_alert_reports(db):
    assert list(reports.low_stock(db)["name"]) == ["Soap"]
    exp = reports.expiring(db)
    assert set(exp["name"]) == {"Milk 1L", "Old Curd"} and exp[exp.name == "Old Curd"].iloc[0]["days_left"] < 0


def test_sales_analysis_with_pandas(db):
    milk, rice = pid(db, "Milk 1L"), pid(db, "Rice 1kg")
    models.create_bill(db, 2, [(milk, 3), (rice, 1)])
    models.create_bill(db, 2, [(milk, 1)], discount_pct=50)
    today = date.today().isoformat()
    d = reports.daily_sales(db, today, today)
    assert d.iloc[0]["bills"] == 2 and d.iloc[0]["revenue"] == 280 + 30
    top = reports.top_products(db)
    assert top.iloc[0]["name"] == "Milk 1L" and top.iloc[0]["units"] == 4
    share = reports.category_share(db)
    assert round(share["share_pct"].sum()) == 100 and share.iloc[0]["category"] == "Dairy"
    k = reports.kpis(db, today, today)
    assert k["avg_bill"] == 155.0 and k["total_revenue"] == 310.0


def test_slow_moving_products(db):
    models.create_bill(db, 2, [(pid(db, "Milk 1L"), 5)])
    names = set(reports.slow_moving(db)["name"])
    assert "Milk 1L" not in names and "Rice 1kg" in names


def test_report_pages_survive_bad_dates(admin):
    r = admin.get("/reports?start=banana&end=2026-99-99")
    assert r.status_code == 200 and b"not a valid date" in r.data
    assert admin.get("/reports/chart/daily.png?start=zzz").status_code == 200
