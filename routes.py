"""Web routes. Role rules: cashier -> billing only, admin -> everything."""
import secrets
from datetime import date, timedelta
from functools import wraps
from flask import (Blueprint, render_template, request, redirect, url_for, flash, session, g, abort,
                   Response, current_app)
import models, reports, utils
from database import get_db
from utils import ValidationError

bp = Blueprint("main", __name__)


# ---------- session, csrf, decorators ----------
@bp.before_app_request
def load_user():
    g.user = None
    if session.get("user_id"):
        g.user = get_db().execute("SELECT user_id, username, role FROM users WHERE user_id = ?",
                                  (session["user_id"],)).fetchone()
    if request.method == "POST" and not current_app.config.get("TESTING"):
        if not secrets.compare_digest(request.form.get("csrf_token", ""), session.get("csrf", "x")):
            abort(400)


@bp.app_context_processor
def inject():
    if "csrf" not in session:
        session["csrf"] = secrets.token_hex(16)
    return {"csrf_token": session["csrf"], "user": g.get("user")}


def login_required(view):
    @wraps(view)
    def wrapped(*a, **kw):
        if g.user is None:
            return redirect(url_for("main.login", next=request.path))
        return view(*a, **kw)
    return wrapped


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapped(*a, **kw):
        if g.user["role"] != "admin":
            abort(403)
        return view(*a, **kw)
    return wrapped


def date_range():
    """start/end from the query string; falls back to the last 30 days on bad input."""
    today = date.today()
    start, end = request.args.get("start", ""), request.args.get("end", "")
    try:
        start = utils.parse_date(start, "Start date") or (today - timedelta(days=29)).isoformat()
        end = utils.parse_date(end, "End date") or today.isoformat()
        if start > end:
            raise ValidationError("Start date must not be after the end date.")
    except ValidationError as e:
        flash(" ".join(e.messages) + " Showing the last 30 days instead.", "error")
        start, end = (today - timedelta(days=29)).isoformat(), today.isoformat()
    return start, end


def csv_response(text, name):
    return Response(text, mimetype="text/csv", headers={"Content-Disposition": f"attachment; filename={name}"})


# ---------- auth ----------
@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        row = models.authenticate(get_db(), request.form.get("username"), request.form.get("password"))
        if row is None:
            flash("Wrong username or password.", "error")
        else:
            session.clear()
            session["user_id"] = row["user_id"]
            nxt = request.args.get("next", "")
            return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else url_for("main.index"))
    return render_template("login.html")


@bp.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("main.login"))


# ---------- dashboard ----------
@bp.route("/")
@login_required
def index():
    db, today = get_db(), date.today().isoformat()
    if g.user["role"] == "admin":
        start = (date.today() - timedelta(days=29)).isoformat()
        return render_template("dashboard.html", k=reports.kpis(db, start, today), today_k=reports.kpis(db, today, today),
                               low=reports.low_stock(db).head(6), exp=reports.expiring(db).head(6),
                               recent=models.recent_bills(db))
    return render_template("dashboard.html", k=None, today_k=reports.kpis(db, today, today),
                           recent=models.recent_bills(db, 8, g.user["user_id"]))


# ---------- products (admin) ----------
@bp.route("/products")
@admin_required
def products():
    db = get_db()
    q, cat, status = request.args.get("q", "").strip(), request.args.get("category", ""), request.args.get("status", "")
    return render_template("products.html", items=models.list_products(db, q, cat, status), cats=models.categories(db),
                           q=q, cat=cat, status=status, today=date.today().isoformat(),
                           soon=(date.today() + timedelta(days=15)).isoformat())


def _form_product(pid=None):
    db = get_db()
    product = models.get_product(db, pid) if pid else None
    if pid and product is None:
        abort(404)
    form = dict(product) if product else {}
    if request.method == "POST":
        form = request.form.to_dict()
        try:
            if pid:
                models.update_product(db, pid, form)
                flash("Product updated.", "ok")
            else:
                models.add_product(db, form)
                flash("Product added.", "ok")
            return redirect(url_for("main.products"))
        except ValidationError as e:
            for m in e.messages:
                flash(m, "error")
    return render_template("product_form.html", form=form, pid=pid, suppliers=models.suppliers(db),
                           cats=models.categories(db))


@bp.route("/products/new", methods=["GET", "POST"])
@admin_required
def product_new():
    return _form_product()


@bp.route("/products/<int:pid>/edit", methods=["GET", "POST"])
@admin_required
def product_edit(pid):
    return _form_product(pid)


@bp.route("/products/<int:pid>/delete", methods=["POST"])
@admin_required
def product_delete(pid):
    try:
        models.delete_product(get_db(), pid)
        flash("Product deleted.", "ok")
    except ValidationError as e:
        flash(" ".join(e.messages), "error")
    return redirect(url_for("main.products"))


@bp.route("/products/import", methods=["POST"])
@admin_required
def products_import():
    f = request.files.get("file")
    if not f or not f.filename:
        flash("Choose a CSV file first.", "error")
        return redirect(url_for("main.products"))
    try:
        text = f.read().decode("utf-8-sig")
    except UnicodeDecodeError:
        flash("That file is not a readable UTF-8 CSV.", "error")
        return redirect(url_for("main.products"))
    try:
        added, errors = models.import_products_csv(get_db(), text)
        flash(f"Imported {added} product(s). {len(errors)} row(s) skipped.", "ok" if added else "error")
        for e in errors[:6]:
            flash(e, "error")
    except ValidationError as e:
        flash(" ".join(e.messages), "error")
    return redirect(url_for("main.products"))


@bp.route("/products/export")
@admin_required
def products_export():
    rows = models.list_products(get_db())
    cols = ["name", "category", "unit_price", "stock_qty", "reorder_level", "expiry_date"]
    return csv_response(utils.rows_to_csv(rows, cols), "products.csv")


# ---------- billing (admin + cashier) ----------
@bp.route("/billing", methods=["GET", "POST"])
@login_required
def billing():
    db = get_db()
    if request.method == "POST":
        lines = list(zip(request.form.getlist("product_id"), request.form.getlist("quantity")))
        try:
            sale_id = models.create_bill(db, g.user["user_id"], lines, request.form.get("discount", 0))
            flash("Bill saved. Stock updated.", "ok")
            return redirect(url_for("main.bill", sale_id=sale_id))
        except ValidationError as e:
            for m in e.messages:
                flash(m, "error")
    stock = [{"id": p["product_id"], "name": p["name"], "price": p["unit_price"], "stock": p["stock_qty"]}
             for p in models.list_products(db) if p["stock_qty"] > 0]
    return render_template("billing.html", stock=stock)


@bp.route("/bills/<int:sale_id>")
@login_required
def bill(sale_id):
    sale, items = models.get_bill(get_db(), sale_id)
    if sale is None:
        abort(404)
    return render_template("bill.html", sale=sale, items=items, number=utils.bill_number(sale_id))


@bp.route("/bills/<int:sale_id>.pdf")
@login_required
def bill_pdf(sale_id):
    sale, items = models.get_bill(get_db(), sale_id)
    if sale is None:
        abort(404)
    return Response(utils.bill_pdf(sale, items, sale["username"]), mimetype="application/pdf",
                    headers={"Content-Disposition": f"inline; filename={utils.bill_number(sale_id)}.pdf"})


@bp.route("/bills/<int:sale_id>.csv")
@login_required
def bill_csv(sale_id):
    sale, items = models.get_bill(get_db(), sale_id)
    if sale is None:
        abort(404)
    return csv_response(utils.bill_csv(sale, items), f"{utils.bill_number(sale_id)}.csv")


# ---------- reports (admin) ----------
@bp.route("/reports")
@admin_required
def reports_page():
    db = get_db()
    start, end = date_range()
    metric = "quantity" if request.args.get("metric") == "quantity" else "revenue"
    return render_template("reports.html", start=start, end=end, metric=metric, k=reports.kpis(db, start, end),
                           daily=reports.daily_sales(db, start, end).tail(14), monthly=reports.monthly_sales(db, start, end),
                           top=reports.top_products(db, start, end, 10, metric), cat=reports.category_share(db, start, end),
                           low=reports.low_stock(db), exp=reports.expiring(db), slow=reports.slow_moving(db))


@bp.route("/reports/chart/<kind>.png")
@admin_required
def report_chart(kind):
    start, end = date_range()
    metric = "quantity" if request.args.get("metric") == "quantity" else "revenue"
    if kind not in ("daily", "monthly", "top", "category"):
        abort(404)
    return Response(reports.chart(get_db(), kind, start, end, metric), mimetype="image/png")


@bp.route("/reports/export/<name>.csv")
@admin_required
def report_export(name):
    db = get_db()
    start, end = date_range()
    table = {"daily": lambda: reports.daily_sales(db, start, end), "monthly": lambda: reports.monthly_sales(db, start, end),
             "top": lambda: reports.top_products(db, start, end), "category": lambda: reports.category_share(db, start, end),
             "low_stock": lambda: reports.low_stock(db), "expiry": lambda: reports.expiring(db),
             "slow_moving": lambda: reports.slow_moving(db)}.get(name)
    if table is None:
        abort(404)
    return csv_response(utils.df_to_csv(table()), f"{name}_report.csv")


# ---------- errors ----------
@bp.app_errorhandler(403)
@bp.app_errorhandler(404)
@bp.app_errorhandler(400)
@bp.app_errorhandler(413)
@bp.app_errorhandler(500)
def problem(err):
    text = {400: "That request could not be verified. Go back and try again.", 403: "Your role does not have access to this page.",
            404: "We could not find that page.", 413: "That file is too large (limit 2 MB).",
            500: "Something went wrong on our side. Nothing was lost; please try again."}
    code = getattr(err, "code", 500)
    return render_template("error.html", code=code, message=text.get(code, "Something went wrong.")), code
