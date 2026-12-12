import os, sys
from datetime import date, timedelta
import pytest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import create_app
import database, models


@pytest.fixture
def app(tmp_path):
    """Fresh, separate test database for every test. The real greenleaf.db is never touched."""
    path = str(tmp_path / "test.db")
    app = create_app({"TESTING": True, "DATABASE": path})
    db = database.connect(path)
    models.create_user(db, "boss", "secret123", "admin")
    models.create_user(db, "cash", "till456", "cashier")
    today = date.today()
    rows = [("Milk 1L", "Dairy", 60, 20, 5, (today + timedelta(days=5)).isoformat()),      # near expiry
            ("Rice 1kg", "Staples", 100, 50, 10, (today + timedelta(days=300)).isoformat()),
            ("Soap", "Personal Care", 40, 3, 10, None),                                      # low stock
            ("Old Curd", "Dairy", 30, 5, 2, (today - timedelta(days=1)).isoformat())]        # expired
    for r in rows:
        db.execute("INSERT INTO products (name, category, unit_price, stock_qty, reorder_level, expiry_date) VALUES (?,?,?,?,?,?)", r)
    db.commit()
    db.close()
    return app


@pytest.fixture
def db(app):
    conn = database.connect(app.config["DATABASE"])
    yield conn
    conn.close()


def login(client, user, pw):
    return client.post("/login", data={"username": user, "password": pw}, follow_redirects=True)


@pytest.fixture
def admin(app):
    c = app.test_client()
    login(c, "boss", "secret123")
    return c


@pytest.fixture
def cashier(app):
    c = app.test_client()
    login(c, "cash", "till456")
    return c


def stock(db, name):
    return db.execute("SELECT stock_qty FROM products WHERE name = ?", (name,)).fetchone()[0]
