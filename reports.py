"""Analytics with pandas + matplotlib charts. Every function takes an open db connection."""
import io
from datetime import date, timedelta
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter

LOW, HIGH = "0000-01-01", "9999-12-31"


def _items(db, start=None, end=None):
    sql = """SELECT s.sale_id, s.sale_date, s.discount_pct, si.product_id, p.name, p.category, si.quantity, si.price
             FROM sale_items si JOIN sales s ON s.sale_id = si.sale_id JOIN products p ON p.product_id = si.product_id
             WHERE s.sale_date BETWEEN ? AND ?"""
    df = pd.read_sql_query(sql, db, params=(start or LOW, end or HIGH))
    df["revenue"] = df["quantity"] * df["price"] * (1 - df["discount_pct"] / 100)   # discount shared across lines
    return df


def _sales(db, start=None, end=None):
    return pd.read_sql_query("SELECT sale_id, sale_date, total_amount FROM sales WHERE sale_date BETWEEN ? AND ?",
                             db, params=(start or LOW, end or HIGH))


def _period(db, start, end, length):
    """Group sales by day (length=10) or month (length=7)."""
    s, it = _sales(db, start, end), _items(db, start, end)
    if s.empty:
        return pd.DataFrame(columns=["period", "revenue", "bills", "units"])
    s["period"], it["period"] = s["sale_date"].str[:length], it["sale_date"].str[:length]
    out = s.groupby("period").agg(revenue=("total_amount", "sum"), bills=("sale_id", "count"))
    out["units"] = it.groupby("period")["quantity"].sum()
    return out.round(2).reset_index()


def daily_sales(db, start=None, end=None):
    return _period(db, start, end, 10)


def monthly_sales(db, start=None, end=None):
    return _period(db, start, end, 7)


def top_products(db, start=None, end=None, n=10, metric="revenue"):
    df = _items(db, start, end)
    if df.empty:
        return pd.DataFrame(columns=["name", "category", "units", "revenue"])
    g = df.groupby(["name", "category"]).agg(units=("quantity", "sum"), revenue=("revenue", "sum")).reset_index()
    key = "units" if metric == "quantity" else "revenue"
    return g.sort_values(key, ascending=False).head(n).round(2).reset_index(drop=True)


def category_share(db, start=None, end=None):
    df = _items(db, start, end)
    if df.empty:
        return pd.DataFrame(columns=["category", "units", "revenue", "share_pct"])
    g = df.groupby("category").agg(units=("quantity", "sum"), revenue=("revenue", "sum")).reset_index()
    g["share_pct"] = (g["revenue"] / g["revenue"].sum() * 100).round(1)
    return g.sort_values("revenue", ascending=False).round(2).reset_index(drop=True)


def slow_moving(db, days=30, max_units=2, today=None):
    """In stock, but sold max_units or fewer in the last `days` days."""
    today = today or date.today()
    since = (today - timedelta(days=days)).isoformat()
    prods = pd.read_sql_query("SELECT product_id, name, category, stock_qty, unit_price FROM products WHERE stock_qty > 0", db)
    sold = _items(db, since, None).groupby("product_id")["quantity"].sum().rename("sold_recent")
    df = prods.merge(sold, on="product_id", how="left").fillna({"sold_recent": 0})
    df["sold_recent"] = df["sold_recent"].astype(int)
    df["stock_value"] = (df["stock_qty"] * df["unit_price"]).round(2)
    return df[df["sold_recent"] <= max_units].sort_values(["sold_recent", "stock_value"], ascending=[True, False]).reset_index(drop=True)


def low_stock(db):
    return pd.read_sql_query("""SELECT p.product_id, p.name, p.category, p.stock_qty, p.reorder_level,
                                       COALESCE(s.name, '-') AS supplier, COALESCE(s.phone, '') AS supplier_phone
                                FROM products p LEFT JOIN suppliers s USING (supplier_id)
                                WHERE p.stock_qty <= p.reorder_level ORDER BY p.stock_qty - p.reorder_level""", db)


def expiring(db, days=15, today=None):
    today = today or date.today()
    df = pd.read_sql_query("SELECT product_id, name, category, stock_qty, expiry_date FROM products "
                           "WHERE expiry_date IS NOT NULL AND expiry_date <= ? AND stock_qty > 0 ORDER BY expiry_date",
                           db, params=((today + timedelta(days=days)).isoformat(),))
    df["days_left"] = (pd.to_datetime(df["expiry_date"]) - pd.Timestamp(today)).dt.days
    return df


def kpis(db, start=None, end=None, today=None):
    s, it = _sales(db, start, end), _items(db, start, end)
    revenue, bills = float(s["total_amount"].sum()), len(s)
    units = int(it["quantity"].sum()) if not it.empty else 0
    stock_now = int(db.execute("SELECT COALESCE(SUM(stock_qty), 0) FROM products").fetchone()[0])
    avg_stock = stock_now + units / 2        # we only know the end level, so assume stock fell steadily
    cat = category_share(db, start, end)
    return {
        "total_revenue": round(revenue, 2),
        "bills": bills,
        "avg_bill": round(revenue / bills, 2) if bills else 0.0,
        "units_sold": units,
        "stock_turnover": round(units / avg_stock, 2) if avg_stock else 0.0,
        "low_stock_count": len(low_stock(db)),
        "top_category": cat.iloc[0]["category"] if not cat.empty else "-",
        "top_category_share": float(cat.iloc[0]["share_pct"]) if not cat.empty else 0.0,
    }


# ---------- charts ----------
GREEN, DEEP, LEAF, SAND, INK = "#2f7d4f", "#17402b", "#e0a030", "#f7f3ea", "#26302b"


def _style():
    plt.rcParams.update({"figure.facecolor": SAND, "axes.facecolor": SAND, "axes.edgecolor": SAND, "axes.labelcolor": INK,
                         "text.color": INK, "xtick.color": INK, "ytick.color": INK, "axes.spines.top": False,
                         "axes.spines.right": False, "axes.spines.left": False, "axes.grid": True,
                         "grid.color": "#e4ddcc", "axes.axisbelow": True, "font.size": 9})


def _png(fig):
    buf = io.BytesIO()
    fig.tight_layout()
    fig.savefig(buf, format="png", dpi=140)
    plt.close(fig)
    return buf.getvalue()


def _empty(msg="No sales in this date range"):
    fig, ax = plt.subplots(figsize=(7, 3.2))
    ax.text(0.5, 0.5, msg, ha="center", va="center", color="#8a857a"); ax.axis("off")
    return _png(fig)


def chart(db, kind, start=None, end=None, metric="revenue"):
    _style()
    qty = metric == "quantity"
    label = "Units sold" if qty else "Revenue (Rs)"
    fmt = FuncFormatter(lambda x, _: f"{x:,.0f}")
    if kind in ("daily", "monthly"):
        df = daily_sales(db, start, end) if kind == "daily" else monthly_sales(db, start, end)
        if df.empty:
            return _empty()
        fig, ax = plt.subplots(figsize=(7, 3.2))
        y = df["units" if qty else "revenue"]
        if kind == "daily":
            ax.plot(pd.to_datetime(df["period"]), y, color=GREEN, lw=1.8)
            ax.fill_between(pd.to_datetime(df["period"]), y, color=GREEN, alpha=.12)
            fig.autofmt_xdate()
        else:
            ax.bar(df["period"], y, color=GREEN, width=.6)
        ax.set_ylabel(label); ax.yaxis.set_major_formatter(fmt)
        ax.set_title(("Daily" if kind == "daily" else "Monthly") + f" {label.lower()}", loc="left", fontweight="bold")
        return _png(fig)
    if kind == "top":
        df = top_products(db, start, end, 10, metric)
        if df.empty:
            return _empty()
        df = df.iloc[::-1]
        fig, ax = plt.subplots(figsize=(7, 3.8))
        ax.barh(df["name"], df["units" if qty else "revenue"], color=LEAF, height=.65)
        ax.grid(axis="y", visible=False); ax.xaxis.set_major_formatter(fmt); ax.set_xlabel(label)
        ax.set_title("Top 10 products", loc="left", fontweight="bold")
        return _png(fig)
    if kind == "category":
        df = category_share(db, start, end)
        if df.empty:
            return _empty()
        vals = df["units" if qty else "revenue"]
        fig, ax = plt.subplots(figsize=(5.2, 3.8))
        shades = [DEEP, GREEN, "#6aa77f", LEAF, "#c58a1d", "#a9c9b3", "#8a6d3b", "#d9cfae"]
        ax.pie(vals, labels=df["category"], autopct="%1.0f%%", colors=shades[:len(df)], startangle=90,
               pctdistance=.78, wedgeprops={"width": .45, "edgecolor": SAND}, textprops={"fontsize": 8})
        ax.set_title("Category share", loc="left", fontweight="bold")
        return _png(fig)
    raise ValueError("unknown chart")
