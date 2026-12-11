import os
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from flask import Flask, jsonify, render_template, request
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import or_

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "development-only-change-before-deploy")
database_url = os.environ.get("DATABASE_URL", "sqlite:///elnaz_collection.db")
if database_url.startswith("postgres://"):
    database_url = database_url.replace("postgres://", "postgresql://", 1)
app.config["SQLALCHEMY_DATABASE_URI"] = database_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
db = SQLAlchemy(app)


class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    sku = db.Column(db.String(80), unique=True, nullable=False, index=True)
    slug = db.Column(db.String(180), unique=True, nullable=False, index=True)
    title = db.Column(db.String(220), nullable=False, index=True)
    category = db.Column(db.String(30), nullable=False, index=True)
    description = db.Column(db.Text, nullable=False, default="")
    price_toman = db.Column(db.BigInteger, nullable=False)
    compare_at_toman = db.Column(db.BigInteger)
    image_url = db.Column(db.String(1000))
    is_active = db.Column(db.Boolean, nullable=False, default=False, index=True)
    is_featured = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class Order(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_number = db.Column(db.String(32), unique=True, nullable=False, index=True)
    customer_name = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(20), nullable=False)
    province = db.Column(db.String(100), nullable=False)
    city = db.Column(db.String(100), nullable=False)
    address = db.Column(db.Text, nullable=False)
    postal_code = db.Column(db.String(20))
    items_json = db.Column(db.Text, nullable=False)
    total_toman = db.Column(db.BigInteger, nullable=False)
    status = db.Column(db.String(30), nullable=False, default="pending")
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


@app.get("/")
def home():
    return render_template("index.html")


@app.get("/health")
def health():
    return jsonify({"status": "ok", "service": "elnaz-collection"})


@app.get("/api/v1/products")
def products():
    query = Product.query.filter_by(is_active=True)
    category = request.args.get("category", "").strip()
    search = request.args.get("q", "").strip()
    sort = request.args.get("sort", "newest")
    if category in {"women", "men", "kids"}:
        query = query.filter_by(category=category)
    if search:
        term = f"%{search[:100]}%"
        query = query.filter(or_(Product.title.ilike(term), Product.description.ilike(term), Product.sku.ilike(term)))
    if sort == "price_asc":
        query = query.order_by(Product.price_toman.asc())
    elif sort == "price_desc":
        query = query.order_by(Product.price_toman.desc())
    else:
        query = query.order_by(Product.created_at.desc())
    page = max(1, request.args.get("page", 1, type=int))
    per_page = min(48, max(1, request.args.get("per_page", 24, type=int)))
    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    return jsonify({
        "items": [{
            "id": p.id, "sku": p.sku, "slug": p.slug, "title": p.title,
            "category": p.category, "description": p.description,
            "price_toman": p.price_toman, "compare_at_toman": p.compare_at_toman,
            "image_url": p.image_url, "is_featured": p.is_featured
        } for p in pagination.items],
        "page": page, "per_page": per_page, "total": pagination.total,
        "pages": pagination.pages
    })


@app.post("/api/v1/orders")
def create_order():
    data = request.get_json(silent=True) or {}
    required = ("customer_name", "phone", "province", "city", "address", "items")
    if any(not data.get(key) for key in required):
        return jsonify({"error": "لطفاً همه اطلاعات ضروری سفارش را تکمیل کنید."}), 400
    if not isinstance(data["items"], list) or not data["items"] or len(data["items"]) > 50:
        return jsonify({"error": "سبد خرید معتبر نیست."}), 400

    normalized = []
    total = 0
    for row in data["items"]:
        try:
            product_id = int(row.get("product_id"))
            quantity = int(row.get("quantity"))
        except (TypeError, ValueError):
            return jsonify({"error": "اقلام سفارش معتبر نیستند."}), 400
        if quantity < 1 or quantity > 20:
            return jsonify({"error": "تعداد هر کالا باید بین ۱ تا ۲۰ باشد."}), 400
        product = Product.query.filter_by(id=product_id, is_active=True).first()
        if not product:
            return jsonify({"error": "یکی از کالاها دیگر در دسترس نیست؛ سبد را به‌روزرسانی کنید."}), 409
        normalized.append({"product_id": product.id, "sku": product.sku, "title": product.title,
                           "unit_price_toman": product.price_toman, "quantity": quantity})
        total += product.price_toman * quantity

    import json
    import secrets
    order = Order(
        order_number="ELN-" + secrets.token_hex(4).upper(),
        customer_name=str(data["customer_name"]).strip()[:120],
        phone=str(data["phone"]).strip()[:20],
        province=str(data["province"]).strip()[:100],
        city=str(data["city"]).strip()[:100],
        address=str(data["address"]).strip()[:2000],
        postal_code=str(data.get("postal_code", "")).strip()[:20],
        items_json=json.dumps(normalized, ensure_ascii=False),
        total_toman=total
    )
    db.session.add(order)
    db.session.commit()
    return jsonify({"order_number": order.order_number, "status": order.status,
                    "total_toman": total, "message": "سفارش ثبت شد و برای هماهنگی با شما تماس گرفته می‌شود."}), 201


with app.app_context():
    db.create_all()


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
