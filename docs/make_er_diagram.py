"""Draws docs/er_diagram.png (run from the project folder)."""
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

T = {"users": (0.2, 7.2, ["user_id  PK", "username  UNIQUE", "password_hash", "role  admin/cashier"]),
     "suppliers": (0.2, 2.6, ["supplier_id  PK", "name", "phone", "email"]),
     "products": (4.6, 4.4, ["product_id  PK", "name  UNIQUE", "category", "unit_price  >= 0", "stock_qty  >= 0", "reorder_level  >= 0", "expiry_date", "supplier_id  FK"]),
     "sales": (4.6, 8.6, ["sale_id  PK", "sale_date", "sale_time", "user_id  FK", "subtotal", "discount_pct  0-100", "total_amount"]),
     "sale_items": (9.0, 6.6, ["sale_item_id  PK", "sale_id  FK", "product_id  FK", "quantity  > 0", "price"])}
fig, ax = plt.subplots(figsize=(11, 7.6)); ax.set_xlim(0, 13); ax.set_ylim(0, 10.2); ax.axis("off"); fig.patch.set_facecolor("#f7f3ea")
box = {}
for name, (x, ytop, cols) in T.items():
    h = 0.8 + 0.42 * len(cols); y = ytop - h; w = 3.6
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.12", fc="#fffdf8", ec="#17402b", lw=1.6))
    ax.add_patch(FancyBboxPatch((x, ytop - 0.5), w, 0.5, boxstyle="round,pad=0.02,rounding_size=0.12", fc="#17402b", ec="#17402b"))
    ax.text(x + w / 2, ytop - 0.25, name, ha="center", va="center", color="white", fontweight="bold", fontsize=11)
    for i, c in enumerate(cols):
        ax.text(x + 0.2, ytop - 0.85 - 0.42 * i, c, va="center", fontsize=9, color="#e0a030" if "PK" in c else "#26302b", fontweight="bold" if "PK" in c else "normal")
    box[name] = (x, y, w, h)
def link(a, b, ya, yb, side_a="r", side_b="l", label=""):
    xa = box[a][0] + (box[a][2] if side_a == "r" else 0); xb = box[b][0] + (box[b][2] if side_b == "r" else 0)
    ax.annotate("", xy=(xb, yb), xytext=(xa, ya), arrowprops=dict(arrowstyle="-|>", color="#2f7d4f", lw=1.6))
    ax.text((xa + xb) / 2, (ya + yb) / 2 + 0.18, label, ha="center", fontsize=8.5, color="#2f7d4f")
link("users", "sales", 6.0, 7.7, label="1 : many")
link("suppliers", "products", 1.5, 3.2, label="1 : many")
link("sales", "sale_items", 7.2, 5.4, label="1 : many")
link("products", "sale_items", 3.0, 5.0, label="1 : many")
ax.text(0.2, 9.7, "GreenLeaf Grocers: ER diagram (3NF)", fontsize=14, fontweight="bold", color="#17402b", family="serif")
fig.savefig("docs/er_diagram.png", dpi=150, bbox_inches="tight", facecolor=fig.get_facecolor())
