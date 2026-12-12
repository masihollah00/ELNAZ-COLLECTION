import csv
import hashlib
import hmac
import io
import json
import os
import re
import secrets
from urllib.parse import urlparse
from datetime import datetime, date, time, timezone, timedelta
from decimal import Decimal
from functools import wraps

from flask import Flask, abort, flash, jsonify, redirect, render_template, request, session, url_for
from flask_sqlalchemy import SQLAlchemy
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_migrate import Migrate
from sqlalchemy import or_, text
from werkzeug.middleware.proxy_fix import ProxyFix

app = Flask(__name__)
if not os.environ.get("SECRET_KEY"):
    app.logger.warning("SECRET_KEY is not configured; sessions will be invalidated when the process restarts.")
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_port=1)
app.config.update(
    SECRET_KEY=os.environ.get("SECRET_KEY") or secrets.token_urlsafe(32),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_NAME="elnaz_admin_session",
    SESSION_REFRESH_EACH_REQUEST=True,
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "true").lower() == "true",
    PERMANENT_SESSION_LIFETIME=60 * 60 * 8,
    MAX_CONTENT_LENGTH=45 * 1024 * 1024,  # 8 images × 5 MB plus multipart overhead
)
database_url = os.environ.get("DATABASE_URL", "sqlite:///elnaz_collection.db")
if database_url.startswith("postgres://"):
    database_url = database_url.replace("postgres://", "postgresql://", 1)
app.config["SQLALCHEMY_DATABASE_URI"] = database_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
db = SQLAlchemy(app)
migrate = Migrate(app, db)
limiter = Limiter(get_remote_address, app=app, default_limits=[], storage_uri=os.environ.get("RATELIMIT_STORAGE_URI", "memory://"))

ORDER_STATUSES = {
    "pending": "در انتظار بررسی", "confirmed": "تأیید شده",
    "preparing": "در حال آماده‌سازی", "shipped": "ارسال شده",
    "delivered": "تحویل شده", "cancelled": "لغو شده",
}
ORDER_TRANSITIONS = {
    "pending": {"confirmed", "cancelled"},
    "confirmed": {"preparing", "cancelled"},
    "preparing": {"shipped", "cancelled"},
    "shipped": {"delivered"},
    "delivered": set(),
    "cancelled": set(),
}


ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}


def normalize_digits(value):
    digits = str(value or "")
    return digits.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))


def normalize_product_slug(value, fallback):
    candidate = str(value or fallback or "").strip().lower()
    slug = re.sub(r"[^a-z0-9]+", "-", candidate).strip("-")[:180]
    if not slug:
        digest = hashlib.sha256(str(fallback).encode("utf-8")).hexdigest()[:12]
        slug = "product-" + digest
    return slug


def valid_public_image_url(value):
    value = str(value or "").strip()
    if not value:
        return None
    parsed = urlparse(value)
    if parsed.scheme != "https" or not parsed.netloc or parsed.username or parsed.password:
        raise ValueError("نشانی تصویر باید یک آدرس امن HTTPS باشد.")
    return value[:1000]


def upload_product_images(files):
    files = [item for item in files if item and item.filename]
    if not files:
        return []
    if len(files) > 8:
        raise ValueError("حداکثر ۸ تصویر را در هر بار انتخاب کنید.")
    public_key = os.environ.get("UPLOADCARE_PUBLIC_KEY", "").strip()
    if not public_key:
        raise ValueError("برای آپلود تصویر، متغیر UPLOADCARE_PUBLIC_KEY در Render تنظیم نشده است.")
    from PIL import Image
    import requests
    uploaded = []
    for image_file in files:
        image_file.stream.seek(0)
        if len(image_file.stream.read(5 * 1024 * 1024 + 1)) > 5 * 1024 * 1024:
            raise ValueError("حجم هر تصویر باید حداکثر ۵ مگابایت باشد.")
        image_file.stream.seek(0)
        extension = image_file.filename.rsplit(".", 1)[-1].lower() if "." in image_file.filename else ""
        if extension not in ALLOWED_IMAGE_EXTENSIONS:
            raise ValueError("فرمت مجاز تصویر فقط JPG، PNG و WEBP است.")
        image_file.stream.seek(0)
        try:
            image = Image.open(image_file.stream)
            if image.format not in {"JPEG", "PNG", "WEBP"} or image.width > 6000 or image.height > 6000:
                raise ValueError("مشخصات تصویر مجاز نیست.")
            image.verify()
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError("یکی از فایل‌ها تصویر سالم و معتبری نیست.") from exc
        image_file.stream.seek(0)
        mime_type = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp"}[extension]
        try:
            response = requests.post(
                "https://upload.uploadcare.com/base/",
                data={"UPLOADCARE_PUB_KEY": public_key, "UPLOADCARE_STORE": "1"},
                files={"file": (image_file.filename, image_file.stream, mime_type)},
                timeout=(10, 60),
            )
            response.raise_for_status()
            result = response.json()
        except (requests.RequestException, ValueError) as exc:
            app.logger.exception("Uploadcare upload failed")
            raise ValueError("بارگذاری تصویر در Uploadcare انجام نشد؛ اتصال سرویس را بررسی کنید.") from exc
        file_uuid = result.get("file") if isinstance(result, dict) else None
        if not isinstance(file_uuid, str) or not re.fullmatch(r"[0-9a-fA-F-]{36}", file_uuid):
            raise ValueError("پاسخ سرویس تصاویر معتبر نیست.")
        cdn_base = os.environ.get("UPLOADCARE_CDN_BASE", "https://ucarecdn.com").strip().rstrip("/")
        parsed_cdn = urlparse(cdn_base)
        if parsed_cdn.scheme != "https" or not parsed_cdn.netloc or parsed_cdn.username or parsed_cdn.password:
            raise ValueError("نشانی CDN تصاویر در تنظیمات Render معتبر نیست.")
        uploaded.append(f"{cdn_base}/{file_uuid}/")
    return uploaded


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
    gallery_json = db.Column(db.Text, nullable=False, default="[]")
    variants_json = db.Column(db.Text, nullable=False, default="{}")
    stock_quantity = db.Column(db.Integer, nullable=False, default=0)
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
    coupon_code = db.Column(db.String(40))
    subtotal_toman = db.Column(db.BigInteger, nullable=False, default=0)
    discount_toman = db.Column(db.BigInteger, nullable=False, default=0)
    shipping_toman = db.Column(db.BigInteger, nullable=False, default=0)
    shipping_provider = db.Column(db.String(80), nullable=False, default="")
    tracking_code = db.Column(db.String(100), nullable=False, default="")
    tracking_url = db.Column(db.String(500), nullable=False, default="")
    shipped_at = db.Column(db.DateTime)
    delivery_note = db.Column(db.String(500), nullable=False, default="")
    points_awarded = db.Column(db.Boolean, nullable=False, default=False)
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class ProductReview(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("product.id"), nullable=False, index=True)
    order_id = db.Column(db.Integer, db.ForeignKey("order.id"), nullable=False, index=True)
    customer_name = db.Column(db.String(120), nullable=False)
    rating = db.Column(db.Integer, nullable=False)
    body = db.Column(db.Text, nullable=False)
    status = db.Column(db.String(16), nullable=False, default="pending", index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


REVIEW_STATUSES = {"pending": "در انتظار بررسی", "approved": "منتشرشده", "rejected": "ردشده"}


class OrderStatusEvent(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("order.id"), nullable=False, index=True)
    event_type = db.Column(db.String(40), nullable=False, default="status")
    title = db.Column(db.String(120), nullable=False)
    message = db.Column(db.String(500), nullable=False, default="")
    customer_visible = db.Column(db.Boolean, nullable=False, default=True, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc), index=True)


def record_order_event(order, event_type, title, message=""):
    db.session.add(OrderStatusEvent(
        order_id=order.id, event_type=event_type[:40],
        title=title[:120], message=message[:500], customer_visible=True
    ))


class ReturnRequest(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey("order.id"), nullable=False, index=True)
    order_number = db.Column(db.String(32), nullable=False, index=True)
    phone = db.Column(db.String(20), nullable=False, index=True)
    customer_name = db.Column(db.String(120), nullable=False, default="")
    request_type = db.Column(db.String(12), nullable=False)
    reason = db.Column(db.String(60), nullable=False)
    item_details = db.Column(db.String(1000), nullable=False, default="")
    customer_note = db.Column(db.Text, nullable=False, default="")
    status = db.Column(db.String(20), nullable=False, default="received", index=True)
    admin_note = db.Column(db.String(1000), nullable=False, default="")
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


RETURN_STATUSES = {
    "received": "ثبت‌شده",
    "reviewing": "در حال بررسی",
    "approved": "تأیید اولیه",
    "rejected": "رد شده",
    "completed": "رسیدگی تکمیل شد",
}
RETURN_TRANSITIONS = {
    "received": {"reviewing", "rejected"},
    "reviewing": {"approved", "rejected"},
    "approved": {"completed"},
    "rejected": set(),
    "completed": set(),
}


class SupportTicket(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    ticket_number = db.Column(db.String(24), unique=True, nullable=False, index=True)
    customer_name = db.Column(db.String(120), nullable=False)
    phone = db.Column(db.String(20), nullable=False, index=True)
    subject = db.Column(db.String(160), nullable=False)
    category = db.Column(db.String(30), nullable=False, default="general")
    status = db.Column(db.String(20), nullable=False, default="open", index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class SupportMessage(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    ticket_id = db.Column(db.Integer, db.ForeignKey("support_ticket.id"), nullable=False, index=True)
    sender = db.Column(db.String(12), nullable=False)
    message = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


SUPPORT_STATUSES = {"open": "باز", "answered": "پاسخ داده‌شده", "closed": "بسته‌شده"}


class Coupon(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(40), unique=True, nullable=False, index=True)
    discount_type = db.Column(db.String(10), nullable=False, default="percent")
    discount_value = db.Column(db.BigInteger, nullable=False)
    minimum_subtotal_toman = db.Column(db.BigInteger, nullable=False, default=0)
    maximum_discount_toman = db.Column(db.BigInteger)
    max_uses = db.Column(db.Integer)
    per_phone_limit = db.Column(db.Integer, nullable=False, default=1)
    used_count = db.Column(db.Integer, nullable=False, default=0)
    starts_at = db.Column(db.DateTime)
    expires_at = db.Column(db.DateTime)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class CustomerAddress(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    phone = db.Column(db.String(20), nullable=False, index=True)
    label = db.Column(db.String(60), nullable=False, default="نشانی")
    province = db.Column(db.String(100), nullable=False)
    city = db.Column(db.String(100), nullable=False)
    address = db.Column(db.Text, nullable=False)
    postal_code = db.Column(db.String(20), nullable=False, default="")
    is_default = db.Column(db.Boolean, nullable=False, default=False, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class LoyaltyAccount(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    phone = db.Column(db.String(20), unique=True, nullable=False, index=True)
    customer_name = db.Column(db.String(120), nullable=False, default="")
    points = db.Column(db.Integer, nullable=False, default=0)
    lifetime_points = db.Column(db.Integer, nullable=False, default=0)
    updated_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class AuditLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    action = db.Column(db.String(80), nullable=False, index=True)
    entity_type = db.Column(db.String(40), nullable=False)
    entity_id = db.Column(db.String(80))
    details = db.Column(db.String(500), nullable=False, default="")
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc), index=True)


def write_audit(action, entity_type, entity_id=None, details=""):
    try:
        db.session.add(AuditLog(action=action, entity_type=entity_type,
                                entity_id=str(entity_id) if entity_id is not None else None,
                                details=str(details)[:500]))
        db.session.commit()
    except Exception:
        db.session.rollback()
        app.logger.exception("Audit log write failed")




def owner_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not session.get("owner_authenticated"):
            return redirect(url_for("admin_login", next=request.path))
        return fn(*args, **kwargs)
    return wrapped


def csrf_token():
    if "_csrf" not in session:
        session["_csrf"] = secrets.token_urlsafe(32)
    return session["_csrf"]


@app.template_filter("from_json")
def from_json_filter(value):
    try:
        return json.loads(value or "{}")
    except (TypeError, ValueError):
        return {}

@app.context_processor
def inject_template_helpers():
    return {"csrf_token": csrf_token, "order_statuses": ORDER_STATUSES, "order_transitions": ORDER_TRANSITIONS}


@app.after_request
def add_security_headers(response):
    if request.path.startswith("/admin"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
        response.headers["Pragma"] = "no-cache"
        response.headers["Vary"] = "Cookie"
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
    response.headers.setdefault("X-Permitted-Cross-Domain-Policies", "none")
    response.headers.setdefault("X-Download-Options", "noopen")
    response.headers.setdefault("X-DNS-Prefetch-Control", "off")
    if request.is_secure:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; base-uri 'self'; object-src 'none'; frame-src 'none'; "
        "frame-ancestors 'none'; form-action 'self'; manifest-src 'self'; worker-src 'self'; "
        "img-src 'self' https: data:; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com data:; "
        "script-src 'self' 'unsafe-inline'; connect-src 'self'; upgrade-insecure-requests"
    )
    return response


@app.before_request
def protect_admin_posts():
    if request.method == "POST" and request.path.startswith("/admin/"):
        supplied = request.form.get("_csrf", "")
        expected = session.get("_csrf", "")
        if not expected or not hmac.compare_digest(supplied, expected):
            abort(400, description="درخواست معتبر نیست؛ صفحه را تازه‌سازی کنید.")


@app.get("/")
def home():
    return render_template("index.html")


@app.get("/health")
def health():
    try:
        db.session.execute(text("SELECT 1"))
        return jsonify({"status": "ok", "database": "ok", "service": "elnaz-collection"}), 200
    except Exception:
        db.session.rollback()
        app.logger.exception("Health check database probe failed")
        return jsonify({"status": "degraded", "database": "unavailable", "service": "elnaz-collection"}), 503


@app.get("/api/v1/products")
@limiter.limit("120 per minute")
def products():
    query = Product.query.filter_by(is_active=True)
    category = request.args.get("category", "").strip()
    search = request.args.get("q", "").strip()
    sort = request.args.get("sort", "newest")
    if category in {"women", "men", "underwear", "hair_accessories"}:
        if category == "underwear":
            query = query.filter(Product.category.in_(["underwear", "kids"]))
        else:
            query = query.filter_by(category=category)
    ids_raw = request.args.get("ids")
    if ids_raw is not None:
        ids = [int(value) for value in ids_raw.split(",") if value.isdigit()][:100]
        query = query.filter(Product.id.in_(ids))
    if search:
        term = f"%{search[:100]}%"
        query = query.filter(or_(Product.title.ilike(term), Product.description.ilike(term), Product.sku.ilike(term)))
    min_price = request.args.get("min_price", type=int)
    max_price = request.args.get("max_price", type=int)
    if min_price is not None and 0 <= min_price <= 10**12:
        query = query.filter(Product.price_toman >= min_price)
    if max_price is not None and 0 <= max_price <= 10**12:
        query = query.filter(Product.price_toman <= max_price)
    availability = request.args.get("availability", "").strip()
    if availability == "in_stock":
        query = query.filter(Product.stock_quantity > 0)
    elif availability == "out_of_stock":
        query = query.filter(Product.stock_quantity <= 0)
    if request.args.get("discount_only") == "1":
        query = query.filter(Product.compare_at_toman.isnot(None),
                             Product.compare_at_toman > Product.price_toman)
    if search:
        query = query.order_by(
            Product.title.ilike(search[:100] + "%").desc(),
            Product.sku.ilike(search[:100] + "%").desc()
        )
    if sort == "price_asc":
        query = query.order_by(Product.price_toman.asc())
    elif sort == "price_desc":
        query = query.order_by(Product.price_toman.desc())
    elif sort == "featured":
        query = query.order_by(Product.is_featured.desc(), Product.created_at.desc())
    elif sort == "name_asc":
        query = query.order_by(Product.title.asc())
    elif sort == "stock_desc":
        query = query.order_by(Product.stock_quantity.desc(), Product.created_at.desc())
    else:
        query = query.order_by(Product.created_at.desc())
    page = max(1, request.args.get("page", 1, type=int))
    per_page = min(48, max(1, request.args.get("per_page", 24, type=int)))
    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    return jsonify({
        "items": [{
            "id": p.id, "sku": p.sku, "slug": p.slug, "title": p.title,
            "category": "underwear" if p.category == "kids" else p.category, "description": p.description,
            "price_toman": p.price_toman, "compare_at_toman": p.compare_at_toman,
            "image_url": p.image_url, "is_featured": p.is_featured,
            "stock_quantity": p.stock_quantity,
            "variants": json.loads(p.variants_json or "{}")
        } for p in pagination.items],
        "page": page, "per_page": per_page, "total": pagination.total, "pages": pagination.pages
    })


@app.get("/api/v1/products/<int:product_id>")
@limiter.limit("180 per minute")
def product_detail(product_id):
    product = Product.query.filter_by(id=product_id, is_active=True).first_or_404()
    try:
        gallery = json.loads(product.gallery_json or "[]")
        variants = json.loads(product.variants_json or "{}")
    except (TypeError, ValueError):
        gallery, variants = [], {}
    if not isinstance(gallery, list):
        gallery = []
    if not isinstance(variants, dict):
        variants = {}
    return jsonify({
        "id": product.id, "sku": product.sku, "slug": product.slug,
        "title": product.title, "category": "underwear" if product.category == "kids" else product.category,
        "description": product.description, "price_toman": product.price_toman,
        "compare_at_toman": product.compare_at_toman, "image_url": product.image_url,
        "gallery": [str(url)[:1000] for url in gallery[:12] if isinstance(url, str)],
        "variants": {
            "sizes": [str(x)[:30] for x in variants.get("sizes", [])[:40] if isinstance(x, str)],
            "colors": [str(x)[:40] for x in variants.get("colors", [])[:40] if isinstance(x, str)]
        },
        "stock_quantity": product.stock_quantity,
        "is_available": product.stock_quantity > 0
    })


@app.post("/api/v1/orders")
@limiter.limit("12 per minute")
def create_order():
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "اطلاعات سفارش معتبر نیست."}), 400
    required = ("customer_name", "phone", "province", "city", "address", "items")
    if any(not data.get(key) for key in required):
        return jsonify({"error": "لطفاً همه اطلاعات ضروری سفارش را تکمیل کنید."}), 400
    if not isinstance(data["items"], list) or not data["items"] or len(data["items"]) > 50:
        return jsonify({"error": "سبد خرید معتبر نیست."}), 400

    customer_name = str(data["customer_name"]).strip()
    phone = normalize_digits(data["phone"]).strip()
    province = str(data["province"]).strip()
    city = str(data["city"]).strip()
    address = str(data["address"]).strip()
    postal_code = normalize_digits(data.get("postal_code", "")).strip()
    if not customer_name or len(customer_name) > 120 or len(phone) < 7 or len(phone) > 20:
        return jsonify({"error": "نام یا شماره تماس معتبر نیست."}), 400
    if any(ch not in "+0123456789()- " for ch in phone):
        return jsonify({"error": "شماره تماس فقط باید شامل رقم و نشانه‌های مجاز باشد."}), 400
    if not province or len(province) > 100 or not city or len(city) > 100 or len(address) > 2000 or len(postal_code) > 20:
        return jsonify({"error": "اطلاعات نشانی معتبر نیست."}), 400

    product_totals = {}
    line_totals = {}
    try:
        for row in data["items"]:
            if not isinstance(row, dict):
                return jsonify({"error": "یکی از اقلام سبد خرید معتبر نیست."}), 400
            product_id, quantity = int(row.get("product_id")), int(row.get("quantity"))
            if product_id < 1 or quantity < 1 or quantity > 20:
                return jsonify({"error": "تعداد هر کالا باید بین ۱ تا ۲۰ باشد."}), 400
            selected_size = str(row.get("size", "")).strip()[:30]
            selected_color = str(row.get("color", "")).strip()[:40]
            key = (product_id, selected_size, selected_color)
            line_totals[key] = line_totals.get(key, 0) + quantity
            product_totals[product_id] = product_totals.get(product_id, 0) + quantity
        if any(quantity > 20 for quantity in line_totals.values()) or any(quantity > 100 for quantity in product_totals.values()):
            return jsonify({"error": "تعداد درخواستی یک کالا بیش از حد مجاز است."}), 400

        products_by_id = {}
        for product_id, requested_quantity in product_totals.items():
            product = Product.query.filter_by(id=product_id, is_active=True).with_for_update().first()
            if not product or product.stock_quantity < requested_quantity:
                db.session.rollback()
                return jsonify({"error": "موجودی یکی از کالاها کافی نیست؛ سبد را بررسی کنید."}), 409
            try:
                variants = json.loads(product.variants_json or "{}")
            except (TypeError, ValueError):
                variants = {}
            if not isinstance(variants, dict):
                variants = {}
            products_by_id[product_id] = (product, variants)

        normalized, total = [], 0
        for (product_id, selected_size, selected_color), quantity in line_totals.items():
            product, variants = products_by_id[product_id]
            sizes = variants.get("sizes", []) if isinstance(variants.get("sizes", []), list) else []
            colors = variants.get("colors", []) if isinstance(variants.get("colors", []), list) else []
            if sizes and selected_size not in sizes:
                db.session.rollback()
                return jsonify({"error": "لطفاً سایز معتبر هر محصول را انتخاب کنید."}), 400
            if colors and selected_color not in colors:
                db.session.rollback()
                return jsonify({"error": "لطفاً رنگ معتبر هر محصول را انتخاب کنید."}), 400
            normalized.append({
                "product_id": product.id, "sku": product.sku, "title": product.title,
                "size": selected_size, "color": selected_color,
                "unit_price_toman": product.price_toman, "quantity": quantity
            })
            total += product.price_toman * quantity

        subtotal = total
        coupon_code = str(data.get("coupon_code", "")).strip().upper()[:40]
        discount = 0
        coupon = None
        if coupon_code:
            coupon = Coupon.query.filter_by(code=coupon_code).with_for_update().first()
            now = datetime.now(timezone.utc)
            if not coupon or not coupon.is_active:
                db.session.rollback()
                return jsonify({"error": "کد تخفیف معتبر یا فعال نیست."}), 400
            starts = coupon.starts_at.replace(tzinfo=timezone.utc) if coupon.starts_at and coupon.starts_at.tzinfo is None else coupon.starts_at
            expires = coupon.expires_at.replace(tzinfo=timezone.utc) if coupon.expires_at and coupon.expires_at.tzinfo is None else coupon.expires_at
            if (starts and now < starts) or (expires and now > expires):
                db.session.rollback()
                return jsonify({"error": "زمان استفاده از این کد تخفیف معتبر نیست."}), 400
            if subtotal < coupon.minimum_subtotal_toman:
                db.session.rollback()
                return jsonify({"error": "مبلغ سبد خرید به حداقل لازم برای این کد تخفیف نرسیده است."}), 400
            if coupon.max_uses is not None and coupon.used_count >= coupon.max_uses:
                db.session.rollback()
                return jsonify({"error": "ظرفیت استفاده از این کد تخفیف تکمیل شده است."}), 400
            prior_uses = Order.query.filter_by(coupon_code=coupon_code, phone=phone).filter(Order.status != "cancelled").count()
            if prior_uses >= max(1, coupon.per_phone_limit):
                db.session.rollback()
                return jsonify({"error": "سقف استفاده از این کد برای این شماره تماس تکمیل شده است."}), 400
            if coupon.discount_type == "percent":
                discount = subtotal * min(100, coupon.discount_value) // 100
            else:
                discount = min(subtotal, coupon.discount_value)
            if coupon.maximum_discount_toman is not None:
                discount = min(discount, coupon.maximum_discount_toman)
            discount = max(0, min(subtotal, discount))
        flat_shipping = max(0, int(os.environ.get("SHIPPING_FLAT_TOMAN", "0") or "0"))
        free_shipping_threshold = max(0, int(os.environ.get("FREE_SHIPPING_THRESHOLD_TOMAN", "0") or "0"))
        shipping = flat_shipping if flat_shipping and (not free_shipping_threshold or subtotal < free_shipping_threshold) else 0
        total = subtotal - discount + shipping

        for product_id, requested_quantity in product_totals.items():
            products_by_id[product_id][0].stock_quantity -= requested_quantity
        if coupon:
            coupon.used_count += 1

        order = Order(
            order_number="ELN-" + secrets.token_hex(8).upper(),
            customer_name=customer_name, phone=phone,
            province=province, city=city, address=address,
            postal_code=postal_code,
            items_json=json.dumps(normalized, ensure_ascii=False),
            total_toman=total, coupon_code=coupon_code or None,
            subtotal_toman=subtotal, discount_toman=discount, shipping_toman=shipping
        )
        db.session.add(order)
        db.session.flush()
        record_order_event(order, "created", "سفارش ثبت شد",
                           "درخواست خرید شما با موفقیت در فروشگاه ثبت شد.")
        db.session.commit()
    except (TypeError, ValueError):
        db.session.rollback()
        return jsonify({"error": "اقلام سفارش معتبر نیستند."}), 400
    except Exception:
        db.session.rollback()
        app.logger.exception("Order creation failed")
        return jsonify({"error": "ثبت سفارش موقتاً ممکن نیست؛ دوباره تلاش کنید."}), 500

    write_audit("order_created", "order", order.id, f"شماره سفارش {order.order_number}")
    return jsonify({
        "order_number": order.order_number, "status": order.status,
        "total_toman": total, "subtotal_toman": subtotal, "discount_toman": discount,
        "shipping_toman": shipping, "message": "درخواست سفارش ثبت شد."
    }), 201


@app.post("/api/v1/customer/overview")
@limiter.limit("5 per minute")
def customer_overview():
    data = request.get_json(silent=True) or {}
    order_number = str(data.get("order_number", "")).strip().upper()[:32]
    phone = normalize_digits(data.get("phone", "")).strip()[:20]
    if not order_number or len(phone) < 7:
        return jsonify({"error": "کد سفارش و شماره تماس معتبر را وارد کنید."}), 400
    verified = Order.query.filter_by(order_number=order_number, phone=phone).first()
    if not verified:
        return jsonify({"error": "اطلاعات واردشده با سفارش ثبت‌شده مطابقت ندارد."}), 404

    orders = Order.query.filter_by(phone=phone).order_by(
        Order.created_at.desc(), Order.id.desc()
    ).limit(25).all()
    order_rows = []
    for order in orders:
        try:
            items = json.loads(order.items_json or "[]")
        except (TypeError, ValueError):
            items = []
        if not isinstance(items, list):
            items = []
        events = OrderStatusEvent.query.filter_by(
            order_id=order.id, customer_visible=True
        ).order_by(OrderStatusEvent.created_at.asc(), OrderStatusEvent.id.asc()).limit(30).all()
        order_rows.append({
            "order_number": order.order_number,
            "status": order.status,
            "status_label": ORDER_STATUSES.get(order.status, "در حال بررسی"),
            "created_at": order.created_at.isoformat(),
            "total_toman": order.total_toman,
            "subtotal_toman": order.subtotal_toman,
            "discount_toman": order.discount_toman,
            "shipping_toman": order.shipping_toman,
            "shipping_provider": order.shipping_provider or "",
            "tracking_code": order.tracking_code or "",
            "tracking_url": order.tracking_url or "",
            "shipped_at": order.shipped_at.isoformat() if order.shipped_at else None,
            "delivery_note": order.delivery_note or "",
            "items": [{
                "title": str(item.get("title", "محصول"))[:160],
                "quantity": max(0, int(item.get("quantity", 0) or 0)),
                "size": str(item.get("size", ""))[:30],
                "color": str(item.get("color", ""))[:40],
                "unit_price_toman": max(0, int(item.get("unit_price_toman", 0) or 0))
            } for item in items if isinstance(item, dict)][:40],
            "events": [{
                "title": event.title, "message": event.message,
                "created_at": event.created_at.isoformat()
            } for event in events]
        })

    returns = ReturnRequest.query.filter_by(phone=phone).order_by(
        ReturnRequest.created_at.desc()
    ).limit(20).all()
    tickets = SupportTicket.query.filter_by(phone=phone).order_by(
        SupportTicket.updated_at.desc()
    ).limit(20).all()
    loyalty = LoyaltyAccount.query.filter_by(phone=phone).first()
    delivered_orders = [order for order in orders if order.status == "delivered"]
    lifetime_spend = sum(max(0, int(order.total_toman or 0)) for order in delivered_orders)
    average_order = round(lifetime_spend / len(delivered_orders)) if delivered_orders else 0
    category_counts = {}
    purchased_product_ids = set()
    for order in delivered_orders:
        try:
            purchased_items = json.loads(order.items_json or "[]")
        except (TypeError, ValueError):
            purchased_items = []
        if not isinstance(purchased_items, list):
            continue
        for purchased_item in purchased_items:
            if not isinstance(purchased_item, dict):
                continue
            product_id = purchased_item.get("product_id")
            try:
                product_id = int(product_id)
            except (TypeError, ValueError):
                continue
            purchased_product_ids.add(product_id)
            purchased_product = db.session.get(Product, product_id)
            if purchased_product:
                category_counts[purchased_product.category] = category_counts.get(purchased_product.category, 0) + max(1, int(purchased_item.get("quantity", 1) or 1))
    favorite_category = max(category_counts, key=category_counts.get) if category_counts else None
    recommendations = []
    if favorite_category:
        recommendations = Product.query.filter(
            Product.is_active.is_(True), Product.stock_quantity > 0,
            Product.category == favorite_category
        ).order_by(Product.is_featured.desc(), Product.created_at.desc(), Product.id.desc()).limit(4).all()
    points_balance = loyalty.points if loyalty else 0
    lifetime_points = loyalty.lifetime_points if loyalty else 0
    addresses = CustomerAddress.query.filter_by(phone=phone).order_by(
        CustomerAddress.is_default.desc(), CustomerAddress.updated_at.desc(),
        CustomerAddress.id.desc()
    ).limit(5).all()
    return jsonify({
        "customer_name": (loyalty.customer_name if loyalty and loyalty.customer_name else verified.customer_name),
        "phone_masked": ("*" * max(0, len(phone) - 4)) + phone[-4:],
        "profile": {"display_name": (loyalty.customer_name if loyalty and loyalty.customer_name else verified.customer_name)},
        "insights": {
            "delivered_order_count": len(delivered_orders),
            "lifetime_spend_toman": lifetime_spend,
            "average_delivered_order_toman": average_order,
            "last_order_at": orders[0].created_at.isoformat() if orders else None,
            "favorite_category": favorite_category,
            "favorite_category_count": category_counts.get(favorite_category, 0) if favorite_category else 0
        },
        "recommendations": [{
            "id": item.id, "title": item.title, "slug": item.slug,
            "price_toman": item.price_toman, "image_url": item.image_url or "",
            "category": item.category, "is_featured": bool(item.is_featured)
        } for item in recommendations],
        "verified_by_order": verified.order_number,
        "order_count": len(orders),
        "orders": order_rows,
        "returns": [{
            "request_number": f"RET-{item.id:06d}",
            "order_number": item.order_number,
            "request_type": "مرجوعی" if item.request_type == "return" else "تعویض",
            "reason": item.reason,
            "status": item.status,
            "status_label": RETURN_STATUSES.get(item.status, "در حال بررسی"),
            "created_at": item.created_at.isoformat(),
            "admin_note": item.admin_note or ""
        } for item in returns],
        "tickets": [{
            "ticket_number": ticket.ticket_number,
            "subject": ticket.subject,
            "status": ticket.status,
            "status_label": SUPPORT_STATUSES.get(ticket.status, "در حال بررسی"),
            "updated_at": ticket.updated_at.isoformat()
        } for ticket in tickets],
        "loyalty": {
            "points": points_balance,
            "lifetime_points": lifetime_points,
            "earned_per_10000_toman": 1
        },
        "addresses": [{
            "id": item.id, "label": item.label, "province": item.province,
            "city": item.city, "address": item.address,
            "postal_code": item.postal_code, "is_default": item.is_default
        } for item in addresses]
    }), 200


@app.post("/api/v1/customer/profile")
@limiter.limit("10 per minute")
def update_customer_profile():
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "اطلاعات پروفایل معتبر نیست."}), 400
    order_number = str(data.get("order_number", "")).strip().upper()[:32]
    phone = normalize_digits(data.get("phone", "")).strip()[:20]
    if not order_number or len(phone) < 7 or not Order.query.filter_by(
        order_number=order_number, phone=phone
    ).first():
        return jsonify({"error": "برای ویرایش پروفایل، کد سفارش و شماره تماس معتبر لازم است."}), 403
    display_name = " ".join(str(data.get("display_name", "")).split())[:120]
    if len(display_name) < 2:
        return jsonify({"error": "نام نمایشی باید حداقل ۲ نویسه باشد."}), 400
    account = LoyaltyAccount.query.filter_by(phone=phone).first()
    if account is None:
        latest_order = Order.query.filter_by(phone=phone).order_by(
            Order.created_at.desc(), Order.id.desc()
        ).first()
        account = LoyaltyAccount(phone=phone, customer_name=display_name,
                                 points=0, lifetime_points=0)
        db.session.add(account)
    else:
        account.customer_name = display_name
    account.updated_at = datetime.now(timezone.utc)
    db.session.commit()
    return jsonify({"message": "پروفایل با موفقیت به‌روزرسانی شد.",
                    "display_name": account.customer_name}), 200


def verified_customer_address_request(data):
    order_number = str(data.get("order_number", "")).strip().upper()[:32]
    phone = normalize_digits(data.get("phone", "")).strip()[:20]
    if not order_number or len(phone) < 7 or not Order.query.filter_by(
        order_number=order_number, phone=phone
    ).first():
        return None, None
    return order_number, phone


@app.post("/api/v1/customer/addresses")
@limiter.limit("30 per minute")
def save_customer_address():
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({"error": "اطلاعات نشانی معتبر نیست."}), 400
    _, phone = verified_customer_address_request(data)
    if not phone:
        return jsonify({"error": "برای مدیریت نشانی، کد سفارش و شماره تماس معتبر لازم است."}), 403
    label = str(data.get("label", "نشانی")).strip()[:60] or "نشانی"
    province = str(data.get("province", "")).strip()[:100]
    city = str(data.get("city", "")).strip()[:100]
    address_text = str(data.get("address", "")).strip()[:2000]
    postal_code = normalize_digits(data.get("postal_code", "")).strip()[:10]
    if not province or not city or len(address_text) < 8:
        return jsonify({"error": "استان، شهر و نشانی کامل را وارد کنید."}), 400
    if postal_code and (len(postal_code) != 10 or not postal_code.isdigit()):
        return jsonify({"error": "کد پستی باید ۱۰ رقم باشد."}), 400
    address_id = data.get("address_id")
    item = None
    if address_id not in (None, ""):
        try:
            address_id = int(address_id)
        except (TypeError, ValueError):
            return jsonify({"error": "شناسه نشانی معتبر نیست."}), 400
        item = CustomerAddress.query.filter_by(id=address_id, phone=phone).first()
        if not item:
            return jsonify({"error": "نشانی موردنظر پیدا نشد."}), 404
    else:
        if CustomerAddress.query.filter_by(phone=phone).count() >= 5:
            return jsonify({"error": "حداکثر ۵ نشانی قابل ذخیره است."}), 409
        item = CustomerAddress(phone=phone)
        db.session.add(item)
    item.label, item.province, item.city = label, province, city
    item.address, item.postal_code = address_text, postal_code
    item.updated_at = datetime.now(timezone.utc)
    make_default = bool(data.get("is_default"))
    existing_default = CustomerAddress.query.filter_by(phone=phone, is_default=True).first()
    if make_default or not existing_default:
        CustomerAddress.query.filter(
            CustomerAddress.phone == phone, CustomerAddress.id != item.id
        ).update({CustomerAddress.is_default: False}, synchronize_session=False)
        item.is_default = True
    db.session.commit()
    return jsonify({
        "message": "نشانی ذخیره شد.",
        "address": {"id": item.id, "label": item.label, "province": item.province,
                    "city": item.city, "address": item.address,
                    "postal_code": item.postal_code, "is_default": item.is_default}
    }), 201 if not address_id else 200


@app.delete("/api/v1/customer/addresses/<int:address_id>")
@limiter.limit("30 per minute")
def delete_customer_address(address_id):
    data = request.get_json(silent=True) or {}
    _, phone = verified_customer_address_request(data)
    if not phone:
        return jsonify({"error": "برای مدیریت نشانی، کد سفارش و شماره تماس معتبر لازم است."}), 403
    item = CustomerAddress.query.filter_by(id=address_id, phone=phone).first()
    if not item:
        return jsonify({"error": "نشانی موردنظر پیدا نشد."}), 404
    was_default = item.is_default
    db.session.delete(item)
    db.session.flush()
    if was_default:
        next_default = CustomerAddress.query.filter_by(phone=phone).order_by(
            CustomerAddress.updated_at.desc(), CustomerAddress.id.desc()
        ).first()
        if next_default:
            next_default.is_default = True
    db.session.commit()
    return jsonify({"message": "نشانی حذف شد."}), 200


@app.post("/api/v1/orders/track")
@limiter.limit("8 per minute")
def track_order():
    data = request.get_json(silent=True) or {}
    order_number = str(data.get("order_number", "")).strip().upper()[:32]
    phone = normalize_digits(data.get("phone", "")).strip()[:20]
    if not order_number or not phone:
        return jsonify({"error": "کد سفارش و شماره تماس را وارد کنید."}), 400
    order = Order.query.filter_by(order_number=order_number, phone=phone).first()
    if not order:
        return jsonify({"error": "سفارشی با این کد و شماره تماس پیدا نشد."}), 404
    return jsonify({
        "order_number": order.order_number,
        "status": order.status,
        "status_label": ORDER_STATUSES.get(order.status, "در حال بررسی"),
        "created_at": order.created_at.isoformat(),
        "total_toman": order.total_toman,
        "shipping_provider": order.shipping_provider or "",
        "tracking_code": order.tracking_code or "",
        "tracking_url": order.tracking_url or "",
        "shipped_at": order.shipped_at.isoformat() if order.shipped_at else None,
        "delivery_note": order.delivery_note or "",
        "notifications": [{
            "type": event.event_type, "title": event.title,
            "message": event.message, "created_at": event.created_at.isoformat()
        } for event in OrderStatusEvent.query.filter_by(
            order_id=order.id, customer_visible=True
        ).order_by(OrderStatusEvent.created_at.asc(), OrderStatusEvent.id.asc()).limit(30).all()],
        "loyalty_points": (LoyaltyAccount.query.filter_by(phone=phone).first().points
                           if LoyaltyAccount.query.filter_by(phone=phone).first() else 0)
    })


@app.get("/admin/login")
def admin_login():
    if session.get("owner_authenticated"):
        return redirect(url_for("admin_dashboard"))
    return render_template("admin_login.html")


@app.post("/admin/login")
@limiter.limit("5 per minute")
def admin_login_post():
    username = os.environ.get("ADMIN_USERNAME", "")
    password = os.environ.get("ADMIN_PASSWORD", "")
    entered_user, entered_pass = request.form.get("username", ""), request.form.get("password", "")
    if not username or not password:
        write_audit("login_unconfigured", "admin", details="تلاش ورود در حالی که اطلاعات مدیر تنظیم نشده بود")
        flash("اطلاعات ورود مدیر در تنظیمات سرور تعریف نشده است.", "error")
        return redirect(url_for("admin_login"))
    valid = hmac.compare_digest(entered_user, username) and hmac.compare_digest(entered_pass, password)
    if not valid:
        write_audit("login_failed", "admin", details="تلاش ناموفق برای ورود؛ اطلاعات ورود ثبت نشد")
        flash("نام کاربری یا رمز عبور صحیح نیست.", "error")
        return redirect(url_for("admin_login"))
    session.clear()
    session["owner_authenticated"] = True
    session.permanent = True
    write_audit("owner_login", "admin", details="ورود موفق مدیر")
    flash("ورود موفقیت‌آمیز بود.", "success")
    return redirect(url_for("admin_dashboard"))


@app.post("/admin/logout")
@owner_required
def admin_logout():
    write_audit("owner_logout", "admin", details="خروج مدیر")
    session.clear()
    return redirect(url_for("admin_login"))


@app.get("/admin")
@owner_required
def admin_dashboard():
    stats = {
        "products": Product.query.count(),
        "active": Product.query.filter_by(is_active=True).count(),
        "orders": Order.query.count(),
        "pending": Order.query.filter_by(status="pending").count(),
        "order_value": db.session.query(db.func.coalesce(db.func.sum(Order.total_toman), 0)).filter(Order.status != "cancelled").scalar(),
        "low_stock": Product.query.filter_by(is_active=True).filter(Product.stock_quantity <= 3).count(),
    }
    recent_orders = Order.query.order_by(Order.created_at.desc()).limit(8).all()
    return render_template("admin_dashboard.html", stats=stats, orders=recent_orders)


@app.get("/admin/analytics")
@owner_required
def admin_analytics():
    from collections import Counter
    from datetime import timedelta
    from flask import Response

    now = datetime.now(timezone.utc)
    today = now.date()
    month_start = today.replace(day=1)
    all_orders = Order.query.order_by(Order.created_at.desc()).all()
    valid_orders = [order for order in all_orders if order.status != "cancelled"]

    def order_day(order):
        created = order.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        return created.astimezone(timezone.utc).date()

    today_orders = [o for o in valid_orders if order_day(o) == today]
    month_orders = [o for o in valid_orders if order_day(o) >= month_start]
    revenue_today = sum(o.total_toman for o in today_orders)
    revenue_month = sum(o.total_toman for o in month_orders)
    revenue_all = sum(o.total_toman for o in valid_orders)
    average_order = round(revenue_all / len(valid_orders)) if valid_orders else 0

    daily_rows = []
    for offset in range(13, -1, -1):
        day = today - timedelta(days=offset)
        day_orders = [o for o in valid_orders if order_day(o) == day]
        daily_rows.append({
            "date": day.strftime("%m-%d"),
            "count": len(day_orders),
            "revenue": sum(o.total_toman for o in day_orders),
        })

    product_sales = Counter()
    product_revenue = Counter()
    for order in valid_orders:
        try:
            rows = json.loads(order.items_json or "[]")
        except (TypeError, ValueError):
            rows = []
        if not isinstance(rows, list):
            continue
        for item in rows:
            if not isinstance(item, dict):
                continue
            title = str(item.get("title") or "محصول بدون نام")[:220]
            try:
                quantity = max(0, int(item.get("quantity", 0)))
                unit_price = max(0, int(item.get("unit_price_toman", item.get("price_toman", item.get("price", 0)))))
            except (TypeError, ValueError):
                continue
            product_sales[title] += quantity
            product_revenue[title] += quantity * unit_price

    best_sellers = [
        {"title": title, "quantity": quantity, "revenue": product_revenue[title]}
        for title, quantity in product_sales.most_common(10)
    ]
    status_counts = {
        key: sum(1 for order in all_orders if order.status == key)
        for key in ORDER_STATUSES
    }

    if request.args.get("export") == "csv":
        output = io.StringIO()
        output.write("\ufeff")
        writer = csv.writer(output)
        writer.writerow(["date_utc", "order_number", "customer", "status", "total_toman"])
        for order in valid_orders:
            writer.writerow([order_day(order).isoformat(), order.order_number,
                             order.customer_name, ORDER_STATUSES.get(order.status, order.status),
                             order.total_toman])
        return Response(output.getvalue(), mimetype="text/csv; charset=utf-8",
                        headers={"Content-Disposition": "attachment; filename=elnaz-sales-report.csv"})

    return render_template(
        "admin_analytics.html", revenue_today=revenue_today,
        revenue_month=revenue_month, revenue_all=revenue_all,
        orders_today=len(today_orders), orders_month=len(month_orders),
        orders_all=len(valid_orders), average_order=average_order,
        daily_rows=daily_rows, best_sellers=best_sellers,
        status_counts=status_counts, total_records=len(all_orders),
    )


def build_admin_product_query(args):
    q = str(args.get("q", "")).strip()[:100]
    category = str(args.get("category", "")).strip()
    visibility = str(args.get("visibility", "")).strip()
    stock_filter = str(args.get("stock", "")).strip()
    featured = str(args.get("featured", "")).strip()
    sort = str(args.get("sort", "newest")).strip()
    query = Product.query
    if q:
        term = f"%{q}%"
        query = query.filter(or_(Product.title.ilike(term), Product.sku.ilike(term), Product.slug.ilike(term)))
    if category in {"women", "men", "underwear", "hair_accessories"}:
        query = query.filter_by(category=category)
    else:
        category = ""
    if visibility == "published":
        query = query.filter_by(is_active=True)
    elif visibility == "draft":
        query = query.filter_by(is_active=False)
    else:
        visibility = ""
    if stock_filter == "out":
        query = query.filter(Product.stock_quantity <= 0)
    elif stock_filter == "low":
        query = query.filter(Product.stock_quantity.between(1, 3))
    elif stock_filter == "available":
        query = query.filter(Product.stock_quantity > 0)
    else:
        stock_filter = ""
    if featured == "yes":
        query = query.filter_by(is_featured=True)
    elif featured == "no":
        query = query.filter_by(is_featured=False)
    else:
        featured = ""
    sort_options = {
        "newest": Product.created_at.desc(),
        "oldest": Product.created_at.asc(),
        "price_high": Product.price_toman.desc(),
        "price_low": Product.price_toman.asc(),
        "stock_low": Product.stock_quantity.asc(),
        "name": Product.title.asc(),
    }
    if sort not in sort_options:
        sort = "newest"
    return query, {"q": q, "category": category, "visibility": visibility,
                   "stock": stock_filter, "featured": featured, "sort": sort}, sort_options


@app.get("/admin/products")
@owner_required
def admin_products():
    query, filters, sort_options = build_admin_product_query(request.args)
    pagination = query.order_by(sort_options[filters["sort"]], Product.id.desc()).paginate(
        page=max(1, request.args.get("page", 1, type=int)), per_page=50, error_out=False
    )
    stats = {
        "total": Product.query.count(),
        "published": Product.query.filter_by(is_active=True).count(),
        "draft": Product.query.filter_by(is_active=False).count(),
        "out": Product.query.filter(Product.stock_quantity <= 0).count(),
        "low": Product.query.filter(Product.stock_quantity.between(1, 3)).count(),
        "featured": Product.query.filter_by(is_featured=True).count(),
        "filtered": query.count(),
    }
    edit_id = request.args.get("edit", type=int)
    editing = db.session.get(Product, edit_id) if edit_id else None
    try:
        variants = json.loads(editing.variants_json or "{}") if editing else {}
    except (TypeError, ValueError):
        variants = {}
    if not isinstance(variants, dict):
        variants = {}
    try:
        gallery_urls = json.loads(editing.gallery_json or "[]") if editing else []
    except (TypeError, ValueError):
        gallery_urls = []
    if not isinstance(gallery_urls, list):
        gallery_urls = []
    gallery_urls = [url for url in gallery_urls[:12] if isinstance(url, str) and url.startswith("https://")]
    return render_template(
        "admin_products.html", products=pagination.items, pagination=pagination,
        editing=editing, sizes_value=", ".join(variants.get("sizes", [])),
        colors_value=", ".join(variants.get("colors", [])), gallery_urls=gallery_urls,
        gallery_value="\n".join(gallery_urls), product_filters=filters, product_stats=stats
    )


@app.post("/admin/products/bulk")
@owner_required
def admin_product_bulk():
    supplied = request.form.get("_csrf", "")
    expected = session.get("_csrf", "")
    if not expected or not hmac.compare_digest(supplied, expected):
        abort(400, description="درخواست معتبر نیست؛ صفحه را تازه‌سازی کنید.")
    raw_ids = request.form.getlist("product_ids")
    ids = list(dict.fromkeys(int(value) for value in raw_ids if value.isdigit()))[:100]
    action = request.form.get("action", "")
    if not ids:
        flash("حداقل یک محصول را انتخاب کنید.", "error")
        return redirect(url_for("admin_products"))
    if action not in {"publish", "draft", "feature", "unfeature", "archive"}:
        abort(400)
    products = Product.query.filter(Product.id.in_(ids)).all()
    for product in products:
        if action == "publish":
            product.is_active = True
        elif action == "draft":
            product.is_active = False
        elif action == "feature":
            product.is_featured = True
        elif action == "unfeature":
            product.is_featured = False
        elif action == "archive":
            product.is_active = False
    db.session.commit()
    write_audit("products_bulk_updated", "catalog",
                details=f"action={action}; requested={len(ids)}; changed={len(products)}")
    labels = {"publish": "منتشر", "draft": "پیش‌نویس", "feature": "ویژه",
              "unfeature": "از حالت ویژه خارج", "archive": "بایگانی"}
    flash(f"{len(products)} محصول {labels[action]} شد.", "success")
    return redirect(url_for("admin_products"))


@app.post("/admin/products/save")
@owner_required
def admin_product_save():
    try:
        product_id = request.form.get("id", "").strip()
        product = db.session.get(Product, int(product_id)) if product_id else Product()
        if product_id and not product:
            abort(404)
        title = request.form.get("title", "").strip()
        sku = request.form.get("sku", "").strip().upper()
        category = request.form.get("category", "").strip()
        price = int(request.form.get("price_toman", "0"))
        stock = int(request.form.get("stock_quantity", "0"))
        if category == "kids":
            category = "underwear"
        if not title or not sku or category not in {"women", "men", "underwear", "hair_accessories"} or price < 0 or stock < 0:
            raise ValueError("اطلاعات پایه محصول معتبر نیست.")
        product.title, product.sku, product.category = title[:220], sku[:80], category
        product.slug = normalize_product_slug(request.form.get("slug", ""), sku)
        product.description = request.form.get("description", "").strip()[:10000]
        product.price_toman, product.stock_quantity = price, stock
        compare = request.form.get("compare_at_toman", "").strip()
        product.compare_at_toman = int(compare) if compare else None
        if product.compare_at_toman is not None and product.compare_at_toman < product.price_toman:
            raise ValueError("قیمت قبل از تخفیف نباید کمتر از قیمت فروش باشد.")
        product.is_active = request.form.get("is_active") == "on"
        product.is_featured = request.form.get("is_featured") == "on"
        sizes = [x.strip()[:30] for x in request.form.get("sizes", "").split(",") if x.strip()]
        colors = [x.strip()[:40] for x in request.form.get("colors", "").split(",") if x.strip()]
        product.variants_json = json.dumps({"sizes": list(dict.fromkeys(sizes))[:40], "colors": list(dict.fromkeys(colors))[:40]}, ensure_ascii=False)

        gallery_text = request.form.get("gallery_urls", "")
        gallery_urls = []
        for raw_url in gallery_text.splitlines():
            if raw_url.strip():
                gallery_urls.append(valid_public_image_url(raw_url.strip()))
        uploaded_urls = upload_product_images(request.files.getlist("gallery_files"))
        gallery_urls = list(dict.fromkeys((gallery_urls + uploaded_urls)))[:12]
        main_image = valid_public_image_url(request.form.get("image_url", "").strip())
        if not main_image and gallery_urls:
            main_image = gallery_urls[0]
        product.image_url = main_image
        product.gallery_json = json.dumps(gallery_urls, ensure_ascii=False)

        db.session.add(product)
        db.session.commit()
        write_audit("product_saved", "product", product.id, f"SKU={product.sku}; images={len(gallery_urls)}")
        flash("اطلاعات محصول و گالری تصاویر ذخیره شد.", "success")
    except (ValueError, TypeError) as exc:
        db.session.rollback()
        flash(str(exc) or "اطلاعات محصول معتبر نیست.", "error")
    except Exception:
        db.session.rollback()
        app.logger.exception("Product save failed")
        flash("ذخیره محصول انجام نشد؛ شناسه کالا، نشانی یکتا و تنظیمات فضای تصاویر را بررسی کنید.", "error")
    return redirect(url_for("admin_products"))


@app.get("/admin/products/export.csv")
@owner_required
def admin_product_export():
    from flask import Response
    query, filters, sort_options = build_admin_product_query(request.args)
    output = io.StringIO()
    output.write("\ufeff")
    fields = ["title", "sku", "slug", "category", "description", "price_toman",
              "compare_at_toman", "stock_quantity", "image_url", "gallery_urls",
              "sizes", "colors", "is_active", "is_featured"]
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    for product in query.order_by(sort_options[filters["sort"]], Product.id.desc()).yield_per(500):
        try:
            gallery = json.loads(product.gallery_json or "[]")
            variants = json.loads(product.variants_json or "{}")
        except (TypeError, ValueError):
            gallery, variants = [], {}
        writer.writerow({
            "title": product.title, "sku": product.sku, "slug": product.slug,
            "category": product.category, "description": product.description,
            "price_toman": product.price_toman, "compare_at_toman": product.compare_at_toman or "",
            "stock_quantity": product.stock_quantity, "image_url": product.image_url or "",
            "gallery_urls": "|".join(x for x in gallery if isinstance(x, str)) if isinstance(gallery, list) else "",
            "sizes": ",".join(variants.get("sizes", [])) if isinstance(variants, dict) else "",
            "colors": ",".join(variants.get("colors", [])) if isinstance(variants, dict) else "",
            "is_active": "true" if product.is_active else "false",
            "is_featured": "true" if product.is_featured else "false"
        })
    return Response(output.getvalue(), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=elnaz-products-filtered.csv"})


@app.post("/admin/products/import")
@owner_required
@limiter.limit("5 per hour")
def admin_product_import():
    uploaded = request.files.get("products_csv")
    if not uploaded or not uploaded.filename.lower().endswith(".csv"):
        flash("فایل CSV معتبر انتخاب کنید.", "error")
        return redirect(url_for("admin_products"))
    raw = uploaded.stream.read(10 * 1024 * 1024 + 1)
    if len(raw) > 10 * 1024 * 1024:
        flash("حجم فایل CSV باید کمتر از ۱۰ مگابایت باشد.", "error")
        return redirect(url_for("admin_products"))
    try:
        text_data = raw.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text_data))
        if reader.fieldnames:
            reader.fieldnames = [str(name or "").strip() for name in reader.fieldnames]
        required_columns = {"title", "sku", "category", "price_toman", "stock_quantity"}
        if not reader.fieldnames or not required_columns.issubset(set(reader.fieldnames)):
            raise ValueError("ستون‌های ضروری CSV موجود نیستند: title، sku، category، price_toman، stock_quantity.")
        rows = list(reader)
        if not rows or len(rows) > 2000:
            raise ValueError("فایل باید بین ۱ تا ۲۰۰۰ ردیف محصول داشته باشد.")
        category_aliases = {
            "زنانه": "women", "مردانه": "men", "لباس زیر": "underwear",
            "اکسسوری مو": "hair_accessories", "مو": "hair_accessories",
            "women": "women", "men": "men", "underwear": "underwear",
            "hair_accessories": "hair_accessories",
        }
        def csv_int(value, field, row_number, optional=False):
            raw_value = normalize_digits(str(value or "").strip().replace(",", "").replace("٬", ""))
            if optional and not raw_value:
                return None
            if not re.fullmatch(r"[0-9]+", raw_value):
                raise ValueError(f"مقدار «{field}» در ردیف {row_number} باید عدد صحیح و غیرمنفی باشد.")
            return int(raw_value)

        prepared, seen_skus, seen_slugs = [], set(), set()
        for index, row in enumerate(rows, start=2):
            if None in row:
                raise ValueError(f"تعداد ستون‌های ردیف {index} با سرستون‌ها هماهنگ نیست.")
            sku = str(row.get("sku", "")).strip().upper()[:80]
            title = str(row.get("title", "")).strip()[:220]
            category_raw = str(row.get("category", "")).strip().lower()
            category = category_aliases.get(category_raw)
            price = csv_int(row.get("price_toman"), "price_toman", index)
            stock = csv_int(row.get("stock_quantity"), "stock_quantity", index)
            compare = csv_int(row.get("compare_at_toman"), "compare_at_toman", index, optional=True)
            if not sku or not title or not category or stock is None:
                raise ValueError(f"اطلاعات پایه ردیف {index} معتبر نیست.")
            if sku in seen_skus:
                raise ValueError(f"شناسه کالا در ردیف {index} تکراری است: {sku}")
            seen_skus.add(sku)
            if compare is not None and compare < price:
                raise ValueError(f"قیمت قبل از تخفیف در ردیف {index} نباید کمتر از قیمت فروش باشد.")
            slug = normalize_product_slug(row.get("slug", ""), sku)
            if slug in seen_slugs:
                raise ValueError(f"نشانی یکتا در ردیف {index} تکراری است: {slug}")
            seen_slugs.add(slug)
            image_url = valid_public_image_url(row.get("image_url", ""))
            gallery = []
            for item in str(row.get("gallery_urls", "")).split("|"):
                if item.strip():
                    gallery.append(valid_public_image_url(item.strip()))
            gallery = list(dict.fromkeys(gallery))[:12]
            if image_url and image_url not in gallery:
                gallery.insert(0, image_url)
            sizes = list(dict.fromkeys(x.strip()[:30] for x in str(row.get("sizes", "")).split(",") if x.strip()))[:40]
            colors = list(dict.fromkeys(x.strip()[:40] for x in str(row.get("colors", "")).split(",") if x.strip()))[:40]
            active_raw = str(row.get("is_active", "")).strip().lower()
            featured_raw = str(row.get("is_featured", "")).strip().lower()
            active = active_raw in {"1", "true", "yes", "on", "بله", "فعال"}
            featured = featured_raw in {"1", "true", "yes", "on", "بله", "فعال"}
            prepared.append({
                "sku": sku, "title": title, "category": category, "price": price,
                "stock": stock, "compare": compare, "slug": slug,
                "image_url": image_url, "gallery": gallery,
                "description": str(row.get("description", "")).strip()[:10000],
                "sizes": sizes, "colors": colors, "active": active, "featured": featured
            })

        existing_by_sku = {p.sku: p for p in Product.query.filter(Product.sku.in_(seen_skus)).all()}
        slug_owners = {p.slug: p for p in Product.query.filter(Product.slug.in_(seen_slugs)).all()}
        for item in prepared:
            owner = slug_owners.get(item["slug"])
            matched = existing_by_sku.get(item["sku"])
            if owner is not None and (matched is None or owner.id != matched.id):
                raise ValueError(f"نشانی یکتای «{item['slug']}» قبلاً برای کالای دیگری ثبت شده است.")
        for item in prepared:
            product = existing_by_sku.get(item["sku"]) or Product(sku=item["sku"])
            product.title = item["title"]
            product.category = item["category"]
            product.price_toman = item["price"]
            product.stock_quantity = item["stock"]
            product.compare_at_toman = item["compare"]
            product.slug = item["slug"]
            product.image_url = item["image_url"] or (item["gallery"][0] if item["gallery"] else None)
            product.gallery_json = json.dumps(item["gallery"], ensure_ascii=False)
            product.description = item["description"]
            product.variants_json = json.dumps({"sizes": item["sizes"], "colors": item["colors"]}, ensure_ascii=False)
            product.is_active = item["active"]
            product.is_featured = item["featured"]
            db.session.add(product)
        db.session.commit()
        write_audit("products_imported", "catalog", details=f"{len(prepared)} ردیف CSV")
        flash(f"درون‌ریزی {len(prepared)} محصول با موفقیت انجام شد.", "success")
    except (UnicodeDecodeError, csv.Error, ValueError, TypeError) as exc:
        db.session.rollback()
        flash(str(exc) or "ساختار فایل CSV معتبر نیست.", "error")
    except Exception:
        db.session.rollback()
        app.logger.exception("Bulk product import failed")
        flash("درون‌ریزی انجام نشد؛ شناسه کالا، نشانی یکتا و داده‌های CSV را بررسی کنید.", "error")
    return redirect(url_for("admin_products"))


@app.post("/admin/products/<int:product_id>/delete")
@owner_required
def admin_product_delete(product_id):
    product = db.session.get(Product, product_id)
    if product:
        product.is_active = False
        product.stock_quantity = 0
        db.session.commit()
        write_audit("product_archived", "product", product_id, f"SKU={product.sku}")
        flash("محصول بایگانی شد؛ سوابق سفارش‌ها محفوظ ماند.", "success")
    return redirect(url_for("admin_products"))


def build_admin_order_query(args):
    q = str(args.get("q", "")).strip()[:100]
    status = str(args.get("status", "")).strip()
    date_from = str(args.get("date_from", "")).strip()[:10]
    date_to = str(args.get("date_to", "")).strip()[:10]
    sort = str(args.get("sort", "newest")).strip()
    query = Order.query
    if q:
        term = f"%{q}%"
        query = query.filter(or_(
            Order.order_number.ilike(term), Order.customer_name.ilike(term),
            Order.phone.ilike(term), Order.province.ilike(term),
            Order.city.ilike(term), Order.postal_code.ilike(term),
            Order.tracking_code.ilike(term)
        ))
    for value, comparison in ((date_from, "from"), (date_to, "to")):
        if value:
            try:
                parsed = datetime.strptime(value, "%Y-%m-%d").replace(tzinfo=timezone.utc)
                if comparison == "from":
                    query = query.filter(Order.created_at >= parsed)
                else:
                    query = query.filter(Order.created_at < parsed + timedelta(days=1))
            except ValueError:
                if comparison == "from":
                    date_from = ""
                else:
                    date_to = ""
    if status in ORDER_STATUSES:
        query = query.filter_by(status=status)
    else:
        status = ""
    sort_options = {
        "newest": Order.created_at.desc(),
        "oldest": Order.created_at.asc(),
        "highest": Order.total_toman.desc(),
        "lowest": Order.total_toman.asc(),
    }
    return query, {"q": q, "status": status, "date_from": date_from,
                   "date_to": date_to, "sort": sort if sort in sort_options else "newest"}, sort_options


@app.get("/admin/orders")
@owner_required
def admin_orders():
    query, filters, sort_options = build_admin_order_query(request.args)
    pagination = query.order_by(sort_options[filters["sort"]], Order.id.desc()).paginate(
        page=max(1, request.args.get("page", 1, type=int)), per_page=50, error_out=False
    )
    summary = query.with_entities(
        db.func.count(Order.id),
        db.func.coalesce(db.func.sum(Order.total_toman), 0),
        db.func.coalesce(db.func.avg(Order.total_toman), 0)
    ).first()
    status_counts = {
        key: Order.query.filter_by(status=key).count() for key in ORDER_STATUSES
    }
    return render_template(
        "admin_orders.html", orders=pagination.items, pagination=pagination,
        search_query=filters["q"], selected_status=filters["status"],
        date_from=filters["date_from"], date_to=filters["date_to"],
        selected_sort=filters["sort"], filtered_total=summary[0] or 0,
        filtered_revenue=int(summary[1] or 0), filtered_average=int(summary[2] or 0),
        status_counts=status_counts, order_statuses=ORDER_STATUSES
    )


@app.post("/admin/orders/<int:order_id>/shipment")
@owner_required
def admin_order_shipment(order_id):
    order = db.session.get(Order, order_id)
    if not order:
        abort(404)
    if order.status not in {"preparing", "shipped"}:
        flash("اطلاعات مرسوله فقط برای سفارش در حال آماده‌سازی یا ارسال‌شده قابل ثبت است.", "error")
        return redirect(url_for("admin_orders"))
    provider = request.form.get("shipping_provider", "").strip()[:80]
    tracking_code = request.form.get("tracking_code", "").strip()[:100]
    tracking_url = request.form.get("tracking_url", "").strip()[:500]
    delivery_note = request.form.get("delivery_note", "").strip()[:500]
    if not provider or not tracking_code:
        flash("نام شرکت پستی و کد رهگیری الزامی است.", "error")
        return redirect(url_for("admin_orders"))
    if tracking_url:
        from urllib.parse import urlparse
        parsed = urlparse(tracking_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc or any(ch.isspace() for ch in tracking_url):
            flash("لینک رهگیری باید یک نشانی معتبر با http یا https باشد.", "error")
            return redirect(url_for("admin_orders"))
    old_status = order.status
    order.shipping_provider = provider
    order.tracking_code = tracking_code
    order.tracking_url = tracking_url
    order.delivery_note = delivery_note
    if order.status == "preparing":
        order.status = "shipped"
        order.shipped_at = datetime.now(timezone.utc)
    elif order.shipped_at is None:
        order.shipped_at = datetime.now(timezone.utc)
    event_message = f"مرسوله با {provider} ثبت شد."
    if delivery_note:
        event_message += " " + delivery_note
    record_order_event(order, "shipment", "اطلاعات ارسال به‌روزرسانی شد", event_message)
    db.session.commit()
    write_audit("shipment_details_updated", "order", order.id,
                f"status={old_status}->{order.status}; provider={provider}; tracking_code_present=True")
    flash("اطلاعات مرسوله ذخیره شد؛ مشتری اکنون می‌تواند کد رهگیری را در پیگیری سفارش ببیند.", "success")
    return redirect(url_for("admin_orders"))


@app.get("/admin/orders/export.csv")
@owner_required
def admin_order_export():
    from flask import Response
    query, filters, sort_options = build_admin_order_query(request.args)
    output = io.StringIO()
    output.write("\ufeff")
    writer = csv.writer(output)
    writer.writerow(["order_number", "created_at", "customer_name", "phone", "province",
                     "city", "address", "postal_code", "items", "subtotal_toman",
                     "discount_toman", "shipping_toman", "total_toman", "coupon_code",
                     "tracking_code", "status"])
    for order in query.order_by(sort_options[filters["sort"]], Order.id.desc()).yield_per(500):
        try:
            items = json.loads(order.items_json or "[]")
        except (TypeError, ValueError):
            items = []
        summary = " | ".join(
            f"{item.get('title','')} x{item.get('quantity',0)} / {item.get('size','')} / {item.get('color','')}"
            for item in items if isinstance(item, dict)
        )
        writer.writerow([order.order_number, order.created_at.isoformat(), order.customer_name,
                         order.phone, order.province, order.city, order.address, order.postal_code,
                         summary, order.subtotal_toman, order.discount_toman, order.shipping_toman,
                         order.total_toman, order.coupon_code or "", order.tracking_code or "",
                         ORDER_STATUSES.get(order.status, order.status)])
    return Response(output.getvalue(), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=elnaz-orders-filtered.csv"})


@app.post("/admin/orders/<int:order_id>/status")
@owner_required
def admin_order_status(order_id):
    order = db.session.get(Order, order_id)
    if not order:
        abort(404)
    new_status = request.form.get("status", "")
    if new_status not in ORDER_STATUSES:
        abort(400)
    if new_status == "shipped" and order.status != "shipped":
        flash("برای ارسال سفارش، شرکت پستی و کد رهگیری را در فرم اطلاعات مرسوله ثبت کنید.", "error")
        return redirect(url_for("admin_orders"))
    if new_status == order.status:
        flash("وضعیت سفارش تغییری نکرد.", "success")
        return redirect(url_for("admin_orders"))
    if new_status not in ORDER_TRANSITIONS.get(order.status, set()):
        flash("این تغییر وضعیت با روند مجاز سفارش سازگار نیست.", "error")
        return redirect(url_for("admin_orders"))
    if order.status != "cancelled" and new_status == "cancelled":
        for row in json.loads(order.items_json):
            product = db.session.get(Product, row["product_id"])
            if product:
                product.stock_quantity += int(row["quantity"])
    old_status = order.status
    order.status = new_status
    if new_status == "cancelled" and order.coupon_code:
        used_coupon = Coupon.query.filter_by(code=order.coupon_code).with_for_update().first()
        if used_coupon and used_coupon.used_count > 0:
            used_coupon.used_count -= 1
    if new_status == "delivered" and not order.points_awarded:
        account = LoyaltyAccount.query.filter_by(phone=order.phone).with_for_update().first()
        if account is None:
            account = LoyaltyAccount(phone=order.phone, customer_name=order.customer_name, points=0, lifetime_points=0)
            db.session.add(account)
        earned = max(0, int(order.total_toman // 10000))
        account.customer_name = order.customer_name
        account.points += earned
        account.lifetime_points += earned
        account.updated_at = datetime.now(timezone.utc)
        order.points_awarded = True
    record_order_event(order, "status", "وضعیت سفارش تغییر کرد",
                       f"وضعیت سفارش شما اکنون «{ORDER_STATUSES.get(new_status, new_status)}» است.")
    db.session.commit()
    write_audit("order_status_changed", "order", order.id, f"{old_status} -> {new_status}")
    flash("وضعیت سفارش به‌روزرسانی شد.", "success")
    return redirect(url_for("admin_orders"))


@app.route("/returns/request", methods=["GET", "POST"])
@limiter.limit("5 per hour", methods=["POST"])
def return_request_form():
    if request.method == "POST":
        supplied = request.form.get("_csrf", "")
        expected = session.get("_csrf", "")
        if not expected or not hmac.compare_digest(supplied, expected):
            abort(400, description="درخواست معتبر نیست؛ صفحه را تازه‌سازی کنید.")
        order_number = request.form.get("order_number", "").strip()[:32]
        phone = normalize_digits(request.form.get("phone", "")).strip()
        request_type = request.form.get("request_type", "")
        reason = request.form.get("reason", "").strip()[:60]
        item_details = request.form.get("item_details", "").strip()[:1000]
        customer_note = request.form.get("customer_note", "").strip()[:2000]
        if not order_number or not phone or request_type not in {"return", "exchange"}:
            flash("کد سفارش، شماره تماس و نوع درخواست را کامل کنید.", "error")
            return render_template("return_request.html", current_year=datetime.now(timezone.utc).year)
        if len(phone) < 7 or len(phone) > 20 or any(ch not in "+0123456789()- " for ch in phone):
            flash("شماره تماس معتبر نیست.", "error")
            return render_template("return_request.html", current_year=datetime.now(timezone.utc).year)
        if not reason or len(reason) < 3 or not item_details:
            flash("علت درخواست و نام کالا یا اقلام موردنظر را وارد کنید.", "error")
            return render_template("return_request.html", current_year=datetime.now(timezone.utc).year)
        order = Order.query.filter_by(order_number=order_number, phone=phone).first()
        if not order:
            flash("سفارشی با این کد و شماره تماس پیدا نشد.", "error")
            return render_template("return_request.html", current_year=datetime.now(timezone.utc).year)
        if order.status not in {"shipped", "delivered"}:
            flash("درخواست بررسی پس از ارسال سفارش امکان‌پذیر است.", "error")
            return render_template("return_request.html", current_year=datetime.now(timezone.utc).year)
        existing = ReturnRequest.query.filter_by(order_id=order.id).filter(
            ReturnRequest.status.notin_(["rejected", "completed"])
        ).first()
        if existing:
            flash("برای این سفارش یک درخواست فعال ثبت شده است. برای پیگیری با پشتیبانی تماس بگیرید.", "error")
            return render_template("return_request.html", current_year=datetime.now(timezone.utc).year)
        record = ReturnRequest(
            order_id=order.id, order_number=order.order_number, phone=order.phone,
            customer_name=order.customer_name, request_type=request_type,
            reason=reason, item_details=item_details, customer_note=customer_note,
        )
        db.session.add(record)
        request_label = "مرجوعی" if request_type == "return" else "تعویض"
        record_order_event(
            order, "after_sales",
            f"درخواست {request_label} ثبت شد",
            "درخواست شما دریافت شد و برای بررسی به واحد پشتیبانی ارجاع شد."
        )
        db.session.commit()
        write_audit("return_request_created", "return_request", record.id,
                    f"order={order.order_number}; type={request_type}")
        flash("درخواست شما ثبت شد. ثبت درخواست به معنی تأیید مرجوعی یا تعویض نیست؛ نتیجه پس از بررسی اعلام می‌شود.", "success")
        return redirect(url_for("return_request_form"))
    return render_template("return_request.html", current_year=datetime.now(timezone.utc).year)


@app.get("/admin/returns")
@owner_required
def admin_returns():
    status = request.args.get("status", "").strip()
    query = ReturnRequest.query
    if status in RETURN_STATUSES:
        query = query.filter_by(status=status)
    records = query.order_by(ReturnRequest.created_at.desc()).limit(250).all()
    counts = {key: ReturnRequest.query.filter_by(status=key).count() for key in RETURN_STATUSES}
    return render_template("admin_returns.html", requests=records, counts=counts,
                           selected_status=status, return_statuses=RETURN_STATUSES,
                           return_transitions=RETURN_TRANSITIONS)


@app.post("/admin/returns/<int:request_id>/update")
@owner_required
def admin_return_update(request_id):
    record = db.session.get(ReturnRequest, request_id)
    if not record:
        abort(404)
    new_status = request.form.get("status", "")
    admin_note = request.form.get("admin_note", "").strip()[:1000]
    if new_status not in RETURN_STATUSES:
        abort(400)
    if new_status == record.status:
        flash("وضعیت درخواست تغییری نکرد.", "success")
        return redirect(url_for("admin_returns"))
    if new_status not in RETURN_TRANSITIONS.get(record.status, set()):
        flash("این تغییر وضعیت برای مرحله فعلی مجاز نیست.", "error")
        return redirect(url_for("admin_returns"))
    old_status = record.status
    record.status = new_status
    record.admin_note = admin_note
    record.updated_at = datetime.now(timezone.utc)
    request_label = "مرجوعی" if record.request_type == "return" else "تعویض"
    public_status = RETURN_STATUSES.get(new_status, "در حال بررسی")
    record_order_event(
        db.session.get(Order, record.order_id), "after_sales",
        f"وضعیت درخواست {request_label} به‌روزرسانی شد",
        f"مرحله رسیدگی به درخواست شما: «{public_status}»."
    )
    db.session.commit()
    write_audit("return_request_updated", "return_request", record.id,
                f"{old_status}->{new_status}; note_present={bool(admin_note)}")
    flash("وضعیت درخواست به‌روزرسانی شد.", "success")
    return redirect(url_for("admin_returns"))


@app.get("/customer")
def customer_center():
    return render_template("customer_center.html", current_year=datetime.now(timezone.utc).year)


@app.get("/support")
def support_page():
    return render_template("support.html", current_year=datetime.now(timezone.utc).year)


@app.post("/api/v1/support/tickets")
@limiter.limit("5 per hour")
def create_support_ticket():
    data = request.get_json(silent=True) or {}
    name = str(data.get("customer_name", "")).strip()[:120]
    phone = normalize_digits(data.get("phone", "")).strip()[:20]
    subject = str(data.get("subject", "")).strip()[:160]
    message = str(data.get("message", "")).strip()[:3000]
    category = str(data.get("category", "general")).strip()
    if not name or len(phone) < 7 or len(phone) > 20 or not subject or not message:
        return jsonify({"error": "نام، شماره تماس، موضوع و متن پیام را کامل کنید."}), 400
    if category not in {"general", "order", "shipping", "return", "product"}:
        category = "general"
    ticket_number = "ELN-SUP-" + secrets.token_hex(4).upper()
    ticket = SupportTicket(ticket_number=ticket_number, customer_name=name,
                           phone=phone, subject=subject, category=category)
    db.session.add(ticket)
    db.session.flush()
    db.session.add(SupportMessage(ticket_id=ticket.id, sender="customer", message=message))
    db.session.commit()
    write_audit("support_ticket_created", "support_ticket", ticket.id, f"category={category}")
    return jsonify({"ticket_number": ticket_number, "status": ticket.status,
                    "message": "درخواست پشتیبانی ثبت شد؛ کد پیگیری را نگه دارید."}), 201


@app.post("/api/v1/support/tickets/<ticket_number>/messages")
@limiter.limit("10 per hour")
def add_customer_support_message(ticket_number):
    data = request.get_json(silent=True) or {}
    phone = normalize_digits(data.get("phone", "")).strip()[:20]
    message = str(data.get("message", "")).strip()[:3000]
    ticket = SupportTicket.query.filter_by(ticket_number=ticket_number.upper(),
                                           phone=phone).first()
    if not ticket:
        return jsonify({"error": "درخواستی با این کد و شماره تماس پیدا نشد."}), 404
    if ticket.status == "closed":
        return jsonify({"error": "این درخواست بسته شده و امکان ارسال پیام جدید ندارد."}), 409
    if not message:
        return jsonify({"error": "متن پیام را وارد کنید."}), 400
    db.session.add(SupportMessage(ticket_id=ticket.id, sender="customer", message=message))
    ticket.status = "open"
    ticket.updated_at = datetime.now(timezone.utc)
    db.session.commit()
    return jsonify({"message": "پیام شما ثبت شد."}), 201


@app.post("/api/v1/support/tickets/lookup")
@limiter.limit("10 per minute")
def lookup_support_ticket():
    data = request.get_json(silent=True) or {}
    phone = normalize_digits(data.get("phone", "")).strip()[:20]
    ticket_number = str(data.get("ticket_number", "")).strip().upper()[:24]
    ticket = SupportTicket.query.filter_by(ticket_number=ticket_number, phone=phone).first()
    if not ticket:
        return jsonify({"error": "درخواستی با این کد و شماره تماس پیدا نشد."}), 404
    messages = SupportMessage.query.filter_by(ticket_id=ticket.id).order_by(
        SupportMessage.created_at.asc(), SupportMessage.id.asc()).limit(100).all()
    return jsonify({"ticket_number": ticket.ticket_number, "subject": ticket.subject,
                    "status": ticket.status, "status_label": SUPPORT_STATUSES[ticket.status],
                    "messages": [{"sender": item.sender, "message": item.message,
                                  "created_at": item.created_at.isoformat()} for item in messages]})


@app.post("/api/v1/products/<int:product_id>/reviews")
@limiter.limit("4 per hour")
def create_product_review(product_id):
    data = request.get_json(silent=True) or {}
    order_number = str(data.get("order_number", "")).strip().upper()[:32]
    phone = normalize_digits(data.get("phone", "")).strip()[:20]
    body = str(data.get("body", "")).strip()[:2000]
    try:
        rating = int(data.get("rating", 0))
    except (TypeError, ValueError):
        rating = 0
    product = db.session.get(Product, product_id)
    if not product or not product.is_active:
        abort(404)
    if rating not in range(1, 6) or not body or not order_number or not phone:
        return jsonify({"error": "کد سفارش، شماره تماس، امتیاز و متن نظر را کامل وارد کنید."}), 400
    order = Order.query.filter_by(order_number=order_number, phone=phone, status="delivered").first()
    if not order:
        return jsonify({"error": "فقط سفارش تحویل‌شده با شماره تماس ثبت‌شده امکان ثبت نظر دارد."}), 403
    try:
        order_items = json.loads(order.items_json or "[]")
    except (TypeError, ValueError):
        order_items = []
    if not isinstance(order_items, list) or not any(isinstance(item, dict) and str(item.get("product_id")) == str(product.id) for item in order_items):
        return jsonify({"error": "این محصول در سفارش تحویل‌شده شما وجود ندارد."}), 403
    if ProductReview.query.filter_by(order_id=order.id, product_id=product.id).first():
        return jsonify({"error": "برای این محصول از این سفارش قبلاً نظر ثبت شده است."}), 409
    review = ProductReview(product_id=product.id, order_id=order.id, customer_name=order.customer_name, rating=rating, body=body)
    db.session.add(review)
    db.session.commit()
    write_audit("product_review_submitted", "product_review", review.id, f"product_id={product.id}")
    return jsonify({"message": "نظر شما ثبت شد و پس از بررسی مدیر منتشر می‌شود."}), 201


@app.get("/admin/reviews")
@owner_required
def admin_reviews():
    status = request.args.get("status", "").strip()
    query = ProductReview.query
    if status in REVIEW_STATUSES:
        query = query.filter_by(status=status)
    reviews = query.order_by(ProductReview.created_at.desc()).limit(300).all()
    counts = {key: ProductReview.query.filter_by(status=key).count() for key in REVIEW_STATUSES}
    products = {item.id: item for item in Product.query.filter(Product.id.in_([r.product_id for r in reviews])).all()} if reviews else {}
    return render_template("admin_reviews.html", reviews=reviews, products=products, counts=counts, selected_status=status, review_statuses=REVIEW_STATUSES)


@app.post("/admin/reviews/<int:review_id>/moderate")
@owner_required
def moderate_product_review(review_id):
    review = db.session.get(ProductReview, review_id)
    if not review:
        abort(404)
    status = request.form.get("status", "")
    if status not in {"approved", "rejected"}:
        flash("وضعیت انتخاب‌شده معتبر نیست.", "error")
        return redirect(url_for("admin_reviews"))
    review.status = status
    db.session.commit()
    write_audit("product_review_moderated", "product_review", review.id, f"status={status}")
    flash("وضعیت نظر به‌روزرسانی شد.", "success")
    return redirect(url_for("admin_reviews"))


@app.get("/admin/support")
@owner_required
def admin_support():
    status = request.args.get("status", "").strip()
    query = SupportTicket.query
    if status in SUPPORT_STATUSES:
        query = query.filter_by(status=status)
    tickets = query.order_by(SupportTicket.updated_at.desc()).limit(250).all()
    counts = {key: SupportTicket.query.filter_by(status=key).count() for key in SUPPORT_STATUSES}
    messages = {ticket.id: SupportMessage.query.filter_by(ticket_id=ticket.id).order_by(
        SupportMessage.created_at.asc(), SupportMessage.id.asc()).limit(100).all() for ticket in tickets}
    return render_template("admin_support.html", tickets=tickets, messages=messages,
                           counts=counts, selected_status=status, support_statuses=SUPPORT_STATUSES)


@app.post("/admin/support/<int:ticket_id>/reply")
@owner_required
def admin_support_reply(ticket_id):
    ticket = db.session.get(SupportTicket, ticket_id)
    if not ticket:
        abort(404)
    message = request.form.get("message", "").strip()[:3000]
    status = request.form.get("status", "answered")
    if not message or status not in SUPPORT_STATUSES:
        flash("متن پاسخ و وضعیت معتبر را وارد کنید.", "error")
        return redirect(url_for("admin_support"))
    if ticket.status == "closed" and status != "closed":
        flash("درخواست بسته‌شده قابل بازگشایی از این فرم نیست.", "error")
        return redirect(url_for("admin_support"))
    db.session.add(SupportMessage(ticket_id=ticket.id, sender="admin", message=message))
    ticket.status = status
    ticket.updated_at = datetime.now(timezone.utc)
    db.session.commit()
    write_audit("support_ticket_replied", "support_ticket", ticket.id, f"status={status}")
    flash("پاسخ پشتیبانی ثبت شد.", "success")
    return redirect(url_for("admin_support"))


@app.get("/admin/customers")
@owner_required
def admin_customers():
    grouped = {}
    for order in Order.query.order_by(Order.created_at.desc()).all():
        row = grouped.setdefault(order.phone, {
            "phone": order.phone, "name": order.customer_name,
            "orders": 0, "spent": 0, "last_order": order.created_at,
            "delivered": 0, "cancelled": 0,
        })
        row["orders"] += 1
        if order.status != "cancelled":
            row["spent"] += int(order.total_toman or 0)
        if order.status == "delivered":
            row["delivered"] += 1
        if order.status == "cancelled":
            row["cancelled"] += 1
        if order.created_at and (not row["last_order"] or order.created_at > row["last_order"]):
            row["last_order"] = order.created_at
        if order.customer_name:
            row["name"] = order.customer_name

    for account in LoyaltyAccount.query.all():
        row = grouped.setdefault(account.phone, {
            "phone": account.phone, "name": account.customer_name,
            "orders": 0, "spent": 0, "last_order": None,
            "delivered": 0, "cancelled": 0,
        })
        if account.customer_name:
            row["name"] = account.customer_name
        row["points"] = account.points
        row["lifetime_points"] = account.lifetime_points

    for row in grouped.values():
        row.setdefault("points", 0)
        row.setdefault("lifetime_points", 0)

    query = request.args.get("q", "").strip()[:100]
    if query:
        needle = normalize_digits(query).casefold()
        grouped_rows = [r for r in grouped.values()
                        if needle in normalize_digits(r["phone"]).casefold()
                        or needle in str(r["name"]).casefold()]
    else:
        grouped_rows = list(grouped.values())
    grouped_rows.sort(key=lambda r: r["last_order"].isoformat() if r["last_order"] else "", reverse=True)

    if request.args.get("export") == "csv":
        output = io.StringIO()
        output.write("\ufeff")
        writer = csv.writer(output)
        writer.writerow(["customer_name", "phone", "orders", "valid_spend_toman",
                         "delivered_orders", "cancelled_orders", "points", "lifetime_points"])
        for row in grouped_rows:
            writer.writerow([row["name"], row["phone"], row["orders"], row["spent"],
                             row["delivered"], row["cancelled"], row["points"], row["lifetime_points"]])
        from flask import Response
        return Response(output.getvalue(), mimetype="text/csv; charset=utf-8",
                        headers={"Content-Disposition": "attachment; filename=elnaz-customers.csv"})

    page = max(1, request.args.get("page", 1, type=int))
    per_page = 25
    total = len(grouped_rows)
    pages = max(1, (total + per_page - 1) // per_page)
    page = min(page, pages)
    visible = grouped_rows[(page - 1) * per_page:page * per_page]
    return render_template("admin_customers.html", customers=visible, q=query,
                           page=page, pages=pages, total=total,
                           total_spend=sum(r["spent"] for r in grouped.values()),
                           total_points=sum(r["points"] for r in grouped.values()))


@app.get("/admin/customer")
@owner_required
def admin_customer_detail():
    phone = normalize_digits(request.args.get("phone", "")).strip()
    if not phone:
        abort(404)
    account = LoyaltyAccount.query.filter_by(phone=phone).first()
    orders = Order.query.filter_by(phone=phone).order_by(Order.created_at.desc()).limit(100).all()
    if not orders and not account:
        abort(404)
    customer_name = account.customer_name if account else (orders[0].customer_name if orders else "")
    return render_template("admin_customer_detail.html", account=account, orders=orders,
                           phone=phone, customer_name=customer_name)


@app.post("/admin/customer/points")
@owner_required
def admin_customer_points():
    phone = normalize_digits(request.form.get("phone", "")).strip()
    account = LoyaltyAccount.query.filter_by(phone=phone).first()
    if account is None and phone:
        latest_order = Order.query.filter_by(phone=phone).order_by(Order.created_at.desc()).first()
        if latest_order:
            account = LoyaltyAccount(phone=phone, customer_name=latest_order.customer_name,
                                     points=0, lifetime_points=0)
            db.session.add(account)
            db.session.flush()
    if not account:
        abort(404)
    try:
        delta = int(normalize_digits(request.form.get("delta", "")))
        reason = str(request.form.get("reason", "")).strip()
        if delta == 0 or abs(delta) > 1000000:
            raise ValueError("مقدار امتیاز باید غیرصفر و حداکثر یک میلیون باشد.")
        if len(reason) < 4 or len(reason) > 240:
            raise ValueError("دلیل تغییر امتیاز را بین ۴ تا ۲۴۰ نویسه وارد کنید.")
        if account.points + delta < 0:
            raise ValueError("موجودی امتیاز مشتری نمی‌تواند منفی شود.")
        account.points += delta
        account.updated_at = datetime.now(timezone.utc)
        db.session.commit()
        write_audit("loyalty_points_adjusted", "loyalty_account", account.id,
                    f"delta={delta}; reason={reason}")
        flash("امتیاز مشتری با موفقیت به‌روزرسانی شد.", "success")
    except (ValueError, TypeError) as exc:
        db.session.rollback()
        flash(str(exc), "error")
    return redirect(url_for("admin_customer_detail", phone=account.phone))


@app.get("/admin/coupons")
@owner_required
def admin_coupons():
    coupons = Coupon.query.order_by(Coupon.created_at.desc()).all()
    edit_id = request.args.get("edit", type=int)
    edit_coupon = db.session.get(Coupon, edit_id) if edit_id else None
    return render_template("admin_coupons.html", coupons=coupons, edit_coupon=edit_coupon)


@app.post("/admin/coupons/save")
@owner_required
def admin_coupon_save():
    try:
        code = request.form.get("code", "").strip().upper()
        discount_type = request.form.get("discount_type", "percent")
        value = int(request.form.get("discount_value", "0"))
        minimum = int(request.form.get("minimum_subtotal_toman", "0") or "0")
        maximum_raw = request.form.get("maximum_discount_toman", "").strip()
        maximum = int(maximum_raw) if maximum_raw else None
        max_uses_raw = request.form.get("max_uses", "").strip()
        max_uses = int(max_uses_raw) if max_uses_raw else None
        per_phone = int(request.form.get("per_phone_limit", "1") or "1")
        starts_raw = request.form.get("starts_at", "").strip()
        expires_raw = request.form.get("expires_at", "").strip()
        starts_at = datetime.fromisoformat(starts_raw) if starts_raw else None
        expires_at = datetime.fromisoformat(expires_raw) if expires_raw else None
        if starts_at and expires_at and starts_at >= expires_at:
            raise ValueError("پایان اعتبار باید بعد از زمان شروع باشد.")
        if not re.fullmatch(r"[A-Z0-9_-]{3,40}", code):
            raise ValueError("کد باید ۳ تا ۴۰ نویسه و فقط شامل حروف انگلیسی، عدد، خط تیره یا زیرخط باشد.")
        if discount_type not in {"percent", "fixed"} or value <= 0 or (discount_type == "percent" and value > 100):
            raise ValueError("مقدار تخفیف معتبر نیست.")
        if minimum < 0 or (maximum is not None and maximum < 0) or (max_uses is not None and max_uses < 1) or per_phone < 1:
            raise ValueError("محدودیت‌های کد تخفیف معتبر نیست.")
        coupon = Coupon.query.filter_by(code=code).first() or Coupon(code=code)
        coupon.discount_type, coupon.discount_value = discount_type, value
        coupon.minimum_subtotal_toman, coupon.maximum_discount_toman = minimum, maximum
        coupon.max_uses, coupon.per_phone_limit = max_uses, per_phone
        coupon.starts_at, coupon.expires_at = starts_at, expires_at
        coupon.is_active = request.form.get("is_active") == "on"
        db.session.add(coupon)
        db.session.commit()
        write_audit("coupon_saved", "coupon", coupon.id, f"کد {code}")
        flash("کد تخفیف ذخیره شد.", "success")
    except (ValueError, TypeError) as exc:
        db.session.rollback()
        flash(str(exc), "error")
    except Exception:
        db.session.rollback()
        app.logger.exception("Coupon save failed")
        flash("ذخیره کد تخفیف انجام نشد؛ کد تکراری یا اطلاعات را بررسی کنید.", "error")
    return redirect(url_for("admin_coupons"))


@app.post("/admin/coupons/<int:coupon_id>/toggle")
@owner_required
def admin_coupon_toggle(coupon_id):
    coupon = db.session.get(Coupon, coupon_id)
    if not coupon:
        abort(404)
    coupon.is_active = not coupon.is_active
    db.session.commit()
    write_audit("coupon_toggled", "coupon", coupon.id, f"active={coupon.is_active}")
    flash("وضعیت کد تخفیف تغییر کرد.", "success")
    return redirect(url_for("admin_coupons"))


@app.get("/admin/backup")
@owner_required
@limiter.limit("3 per hour")
def admin_database_backup():
    """Create an owner-only, on-demand JSON snapshot of the application database."""
    from datetime import datetime, timezone

    write_audit("database_backup_downloaded", "database",
                details="Owner downloaded an on-demand database JSON backup.")
    tables = {}
    with db.engine.connect() as connection:
        for table in db.metadata.sorted_tables:
            rows = connection.execute(table.select()).mappings()
            tables[table.name] = [dict(row) for row in rows]

    payload = {
        "format": "elnaz-collection-database-backup",
        "format_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "service": "ELNAZ COLLECTION",
        "tables": tables,
        "table_counts": {name: len(rows) for name, rows in tables.items()},
    }

    def serialize_value(value):
        if hasattr(value, "isoformat"):
            return value.isoformat()
        return str(value)

    body = json.dumps(payload, ensure_ascii=False, default=serialize_value,
                       separators=(",", ":"))
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    response = app.response_class(body, mimetype="application/json")
    response.headers["Content-Disposition"] = (
        f'attachment; filename="elnaz-collection-backup-{stamp}.json"'
    )
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
    response.headers["Pragma"] = "no-cache"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response



@app.get("/admin/backup/restore")
@owner_required
def admin_backup_restore_page():
    return render_template("admin_backup.html")


@app.post("/admin/backup/restore")
@owner_required
@limiter.limit("5 per hour")
def admin_backup_restore():
    """Restore a complete, schema-matched application snapshot in one transaction."""
    uploaded = request.files.get("backup_file")
    if not uploaded or not uploaded.filename.lower().endswith(".json"):
        flash("فایل JSON نسخه پشتیبان را انتخاب کنید.", "error")
        return redirect(url_for("admin_backup_restore_page"))
    raw = uploaded.stream.read(45 * 1024 * 1024 + 1)
    if len(raw) > 45 * 1024 * 1024:
        flash("حجم نسخه پشتیبان بیش از حد مجاز است.", "error")
        return redirect(url_for("admin_backup_restore_page"))
    if request.form.get("confirm_restore", "") != "بازیابی کامل پایگاه داده":
        flash("برای تأیید عملیات، عبارت مشخص‌شده را دقیق وارد کنید.", "error")
        return redirect(url_for("admin_backup_restore_page"))
    try:
        payload = json.loads(raw.decode("utf-8-sig"))
        if not isinstance(payload, dict) or payload.get("format") != "elnaz-collection-database-backup" or payload.get("format_version") != 1:
            raise ValueError("ساختار یا نسخه فایل پشتیبان پشتیبانی نمی‌شود.")
        tables_payload = payload.get("tables")
        counts_payload = payload.get("table_counts")
        expected_tables = set(db.metadata.tables)
        if not isinstance(tables_payload, dict) or set(tables_payload) != expected_tables:
            raise ValueError("فایل پشتیبان متعلق به ساختار فعلی پایگاه داده نیست.")
        if not isinstance(counts_payload, dict):
            raise ValueError("اطلاعات کنترل تعداد رکوردها معتبر نیست.")
        total_rows = 0
        prepared = {}
        for table in db.metadata.sorted_tables:
            rows = tables_payload.get(table.name)
            if not isinstance(rows, list) or counts_payload.get(table.name) != len(rows):
                raise ValueError("تعداد رکوردهای فایل پشتیبان با اطلاعات کنترل یکسان نیست.")
            total_rows += len(rows)
            if total_rows > 250000:
                raise ValueError("تعداد رکوردهای فایل پشتیبان از سقف ایمن بیشتر است.")
            allowed_columns = {column.name: column for column in table.columns}
            normalized_rows = []
            for row in rows:
                if not isinstance(row, dict) or set(row) != set(allowed_columns):
                    raise ValueError("ساختار یکی از رکوردهای فایل پشتیبان با ستون‌های فعلی یکسان نیست.")
                normalized = {}
                for name, value in row.items():
                    column = allowed_columns[name]
                    if value is not None:
                        try:
                            python_type = column.type.python_type
                        except (AttributeError, NotImplementedError):
                            python_type = str
                        if python_type is datetime:
                            value = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
                            if not getattr(column.type, "timezone", False) and value.tzinfo:
                                value = value.replace(tzinfo=None)
                        elif python_type is date:
                            value = date.fromisoformat(str(value))
                        elif python_type is time:
                            value = time.fromisoformat(str(value))
                        elif python_type is Decimal:
                            value = Decimal(str(value))
                        elif python_type is bool:
                            if not isinstance(value, bool):
                                raise ValueError("مقدار منطقی در فایل پشتیبان معتبر نیست.")
                        elif python_type in (int, float, str):
                            value = python_type(value)
                    normalized[name] = value
                normalized_rows.append(normalized)
            prepared[table.name] = normalized_rows

        with db.engine.begin() as connection:
            for table in reversed(db.metadata.sorted_tables):
                connection.execute(table.delete())
            for table in db.metadata.sorted_tables:
                rows = prepared[table.name]
                if rows:
                    connection.execute(table.insert(), rows)
            if db.engine.dialect.name == "postgresql":
                preparer = db.engine.dialect.identifier_preparer
                for table in db.metadata.sorted_tables:
                    for column in table.primary_key.columns:
                        if getattr(column.type, "python_type", None) is int and getattr(column, "autoincrement", False):
                            table_name = preparer.quote(table.name)
                            column_name = preparer.quote(column.name)
                            connection.execute(text(
                                f"SELECT setval(pg_get_serial_sequence(:table_name, :column_name), "
                                f"COALESCE(MAX({column_name}), 1), MAX({column_name}) IS NOT NULL) "
                                f"FROM {table_name}"
                            ), {"table_name": table.fullname, "column_name": column.name})
        db.session.remove()
        write_audit("database_backup_restored", "database",
                    details=f"Owner restored a validated snapshot containing {total_rows} rows.")
        flash(f"بازیابی نسخه پشتیبان با موفقیت انجام شد؛ {total_rows} رکورد بازیابی شد.", "success")
    except (UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError, OverflowError) as exc:
        db.session.rollback()
        flash(str(exc) or "فایل پشتیبان معتبر نیست؛ هیچ تغییری اعمال نشد.", "error")
    except Exception:
        db.session.rollback()
        app.logger.exception("Database backup restore failed; transaction rolled back")
        flash("بازیابی انجام نشد و تراکنش بازگردانی شد؛ ساختار پایگاه داده و نسخه پشتیبان را بررسی کنید.", "error")
    return redirect(url_for("admin_backup_restore_page"))



@app.get("/admin/system")
@owner_required
def admin_system_status():
    """Private operational checks; never reveal secret values or connection strings."""
    checks = []
    try:
        db.session.execute(text("SELECT 1"))
        database_ok = True
    except Exception:
        db.session.rollback()
        app.logger.exception("Private system status database probe failed")
        database_ok = False
    checks.extend([
        {"name": "پایگاه داده", "ready": database_ok,
         "detail": "اتصال و اجرای پرس‌وجوی آزمایشی موفق بود." if database_ok else "اتصال پایگاه داده در دسترس نیست."},
        {"name": "نشست امن مدیر", "ready": bool(os.environ.get("SECRET_KEY")) and
         os.environ.get("COOKIE_SECURE", "true").lower() == "true",
         "detail": "کلید پایدار و کوکی امن تنظیم شده‌اند." if bool(os.environ.get("SECRET_KEY")) and
         os.environ.get("COOKIE_SECURE", "true").lower() == "true" else "SECRET_KEY پایدار و COOKIE_SECURE=true را بررسی کنید."},
        {"name": "دسترسی مدیر", "ready": bool(os.environ.get("ADMIN_USERNAME") and os.environ.get("ADMIN_PASSWORD")),
         "detail": "اطلاعات ورود مدیر تعریف شده‌اند." if os.environ.get("ADMIN_USERNAME") and os.environ.get("ADMIN_PASSWORD") else "اطلاعات ورود مدیر در محیط اجرا کامل نیست."},
        {"name": "آپلود تصویر", "ready": bool(os.environ.get("UPLOADCARE_PUBLIC_KEY")),
         "detail": "کلید عمومی آپلود تعریف شده است؛ آپلود واقعی باید جداگانه آزمایش شود." if os.environ.get("UPLOADCARE_PUBLIC_KEY") else "UPLOADCARE_PUBLIC_KEY تنظیم نشده است."},
        {"name": "محدودسازی درخواست پایدار", "ready": bool(os.environ.get("RATELIMIT_STORAGE_URI")),
         "detail": "ذخیره‌ساز پایدار تعریف شده است." if os.environ.get("RATELIMIT_STORAGE_URI") else "محدودسازی فعلی حافظه‌ای است و بین چند نمونه سرور مشترک نیست."},
        {"name": "نسخه پشتیبان", "ready": True,
         "detail": "دانلود و بازیابی دستی در برنامه موجود است؛ زمان‌بندی خودکار و ذخیره خارج از سرور نیازمند سرویس بیرونی است."},
    ])
    return render_template("admin_system.html", checks=checks,
                           database_engine=db.engine.dialect.name,
                           secure_cookie=app.config.get("SESSION_COOKIE_SECURE", False),
                           max_upload_mb=app.config.get("MAX_CONTENT_LENGTH", 0) // (1024 * 1024))


@app.get("/admin/settings")
@owner_required
def admin_settings():
    settings = {
        "اطلاعات ورود مدیر": bool(os.environ.get("ADMIN_USERNAME") and os.environ.get("ADMIN_PASSWORD")),
        "کوکی امن HTTPS": os.environ.get("COOKIE_SECURE", "true").lower() == "true",
        "Uploadcare": bool(os.environ.get("UPLOADCARE_PUBLIC_KEY")),
        "کلید پایدار نشست مدیر": bool(os.environ.get("SECRET_KEY")),
        "پایگاه داده": bool(os.environ.get("DATABASE_URL")),
        "محدودسازی درخواست پایدار": bool(os.environ.get("RATELIMIT_STORAGE_URI")),
        "درگاه پرداخت": False,
        "سامانه ارسال": False,
        "اینماد": False,
        "ترب": False,
        "اتصال سرویس هدیه": False,
        "باشگاه مشتریان": True,
        "کد تخفیف": True,
        "پیامک": False,
    }
    shipping = {
        "flat": os.environ.get("SHIPPING_FLAT_TOMAN", "0"),
        "free": os.environ.get("FREE_SHIPPING_THRESHOLD_TOMAN", "0"),
        "provider": os.environ.get("SHIPPING_PROVIDER", "تنظیم نشده"),
    }
    return render_template("admin_settings.html", settings=settings, shipping=shipping,
                           public_host=request.host_url.rstrip("/"))



@app.get("/admin/audit/export.csv")
@owner_required
@limiter.limit("10 per hour")
def admin_audit_export():
    """Download a bounded, spreadsheet-safe audit event export."""
    from flask import Response
    days = request.args.get("days", "30")
    allowed_days = {"7": 7, "30": 30, "90": 90, "all": None}
    if days not in allowed_days:
        abort(400)
    query = AuditLog.query
    if allowed_days[days] is not None:
        cutoff = datetime.now(timezone.utc) - timedelta(days=allowed_days[days])
        query = query.filter(AuditLog.created_at >= cutoff)
    action = request.args.get("action", "").strip()[:80]
    if action:
        query = query.filter(AuditLog.action == action)
    records = query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(10000).all()
    output = io.StringIO()
    output.write("\\ufeff")
    writer = csv.writer(output)
    writer.writerow(["id", "created_at_utc", "action", "entity_type", "entity_id", "details"])
    def safe_cell(value):
        text_value = "" if value is None else str(value)
        if text_value.lstrip().startswith(("=", "+", "-", "@", "\\t", "\\r")):
            return "'" + text_value
        return text_value
    for log in records:
        created = log.created_at
        if created and created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        writer.writerow([
            log.id, created.astimezone(timezone.utc).isoformat() if created else "",
            safe_cell(log.action), safe_cell(log.entity_type), safe_cell(log.entity_id),
            safe_cell(log.details)
        ])
    write_audit("audit_export_downloaded", "audit_log", details=f"days={days}; rows={len(records)}")
    response = Response(output.getvalue(), mimetype="text/csv; charset=utf-8",
                        headers={"Content-Disposition": "attachment; filename=elnaz-audit-log.csv"})
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.get("/admin/audit")
@owner_required
def admin_audit():
    from datetime import timedelta
    cutoff = datetime.now(timezone.utc) - timedelta(days=7)
    recent_cutoff = datetime.now(timezone.utc) - timedelta(hours=1)
    failed_query = AuditLog.query.filter(
        AuditLog.action.in_(["login_failed", "login_unconfigured"]),
        AuditLog.created_at >= cutoff
    )
    failed_logins = failed_query.count()
    recent_failed_logins = AuditLog.query.filter(
        AuditLog.action.in_(["login_failed", "login_unconfigured"]),
        AuditLog.created_at >= recent_cutoff
    ).count()
    successful_logins = AuditLog.query.filter(
        AuditLog.action == "owner_login", AuditLog.created_at >= cutoff
    ).count()
    suspicious_login_activity = recent_failed_logins >= 3
    logs = AuditLog.query.order_by(AuditLog.created_at.desc()).limit(250).all()
    return render_template("admin_audit.html", logs=logs,
                           failed_logins=failed_logins,
                           successful_logins=successful_logins,
                           recent_failed_logins=recent_failed_logins,
                           suspicious_login_activity=suspicious_login_activity)



INFO_PAGES = {
    "shipping": {
        "title": "روش‌های ارسال", "eyebrow": "DELIVERY INFORMATION",
        "intro": "اطلاعات ارسال سفارش‌های ELNAZ COLLECTION",
        "sections": [
            ("هزینه و زمان ارسال", "هزینه و بازه تحویل بر اساس شهر، روش ارسال و شرایط سفارش تعیین می‌شود. پیش از تأیید نهایی سفارش، جزئیات با مشتری هماهنگ خواهد شد."),
            ("نشانی تحویل", "لطفاً هنگام ثبت سفارش، استان، شهر و نشانی دقیق را وارد کنید. مسئولیت بررسی درستی نشانی واردشده بر عهده ثبت‌کننده سفارش است."),
            ("پیگیری", "پس از ثبت سفارش، کد پیگیری نمایش داده می‌شود. وضعیت سفارش را می‌توانید از بخش «پیگیری سفارش» در سایت بررسی کنید.")
        ]
    },
    "returns": {
        "title": "بازگشت و تعویض", "eyebrow": "RETURNS & EXCHANGES",
        "intro": "برای شفافیت در خرید، شرایط هر درخواست پیش از اقدام بررسی می‌شود.",
        "sections": [
            ("ثبت درخواست", "برای ثبت درخواست تعویض یا مرجوعی، از فرم آنلاین این صفحه استفاده کنید. کد سفارش و شماره تماس ثبت‌شده برای تطبیق اطلاعات لازم است."),
            ("شرایط کالا", "امکان رسیدگی به درخواست به وضعیت کالا، زمان ثبت درخواست و مقررات قابل‌اعمال بستگی دارد. شرایط دقیق پیش از نهایی‌کردن خرید باید از پشتیبانی استعلام شود."),
            ("اطلاع‌رسانی", "تا زمانی که شرایط اختصاصی فروشگاه به‌صورت رسمی اعلام نشده، هیچ مهلت یا تضمین مرجوعی ساختگی در این صفحه درج نمی‌شود.")
        ]
    },
    "privacy": {
        "title": "حریم خصوصی", "eyebrow": "PRIVACY",
        "intro": "اطلاعات فقط برای رسیدگی به درخواست خرید و ارتباط مرتبط با سفارش در این سامانه دریافت می‌شود.",
        "sections": [
            ("اطلاعات دریافتی", "نام، شماره تماس، نشانی تحویل و جزئیات اقلام سفارش برای ثبت و پیگیری درخواست خرید دریافت می‌شود."),
            ("پیامک", "این فروشگاه در حال حاضر از سامانه پیامکی یا ارسال پیامک تبلیغاتی استفاده نمی‌کند."),
            ("دسترسی و نگهداری", "اطلاعات سفارش در پایگاه داده فروشگاه نگهداری می‌شود و دسترسی مدیریتی به بخش سفارش‌ها محدود به صاحب فروشگاه است. برای درخواست اصلاح اطلاعات، از پشتیبانی رسمی استفاده کنید.")
        ]
    },
    "terms": {
        "title": "شرایط استفاده", "eyebrow": "TERMS OF SERVICE",
        "intro": "ثبت درخواست در سایت به معنی ثبت اطلاعات اولیه سفارش است و تا زمان تأیید فروشگاه، خرید نهایی یا پرداخت‌شده محسوب نمی‌شود.",
        "sections": [
            ("قیمت و موجودی", "قیمت و موجودی در زمان ثبت درخواست از اطلاعات سامانه خوانده می‌شود. تأیید نهایی سفارش پس از بررسی فروشگاه انجام خواهد شد."),
            ("پرداخت", "پرداخت آنلاین هنوز در این نسخه فعال نشده است. اطلاعات کارت یا رمز بانکی را در فرم سایت وارد نکنید."),
            ("اطلاعات محصول", "تصاویر، توضیحات، سایزبندی و مشخصات هر کالا باید پیش از انتشار توسط صاحب فروشگاه بررسی و تأیید شوند.")
        ]
    },
    "security": {
        "title": "مرکز امنیت و سپر حفاظتی", "eyebrow": "ELNAZ SECURITY COMMAND CENTER",
        "intro": "این سامانه با رویکرد امنیت چندلایه، کنترل دسترسی و حفاظت از اطلاعات توسعه یافته است. امنیت مشتریان، سفارش‌ها و خدمات فروشگاه اولویت اصلی ELNAZ COLLECTION است.",
        "sections": [
            ("اخطار امنیتی رسمی | ZERO TOLERANCE", "این سامانه با رویکرد امنیت چندلایه، کنترل دسترسی و حفاظت از داده‌ها توسعه یافته است. اگر با هدف حملات DDoS، نفوذ، دست‌کاری پایگاه داده، تخریب اطلاعات، سوءاستفاده از آسیب‌پذیری‌ها یا ایجاد اختلال وارد این سامانه شده‌اید، پیام ما کاملاً روشن است: چنین فعالیت‌هایی هیچ جایگاهی در این مجموعه ندارند."),
            ("پیام مستقیم به خرابکاران", "قدرت یک سامانه را با تلاش برای تخریب آن اشتباه نگیرید! تصور نکنید با اجرای حملات، ایجاد اختلال یا تلاش برای نفوذ می‌توانید به‌سادگی ساختار این فروشگاه را تغییر دهید یا زحمات تیم توسعه را از بین ببرید. ELNAZ COLLECTION برای حفاظت از مشتریان، اطلاعات و خدمات خود ارزش بالایی قائل است. امنیت این مجموعه یک موضوع تشریفاتی نیست؛ اولویت اصلی توسعه آن است. وقت خود را صرف خرابکاری نکنید. هرگونه تلاش غیرمجاز برای نفوذ، تخریب، دست‌کاری یا مختل‌کردن سامانه، اقدامی جدی تلقی می‌شود و در صورت ثبت شواهد فنی، بررسی و مستندسازی خواهد شد."),
            ("خط قرمزهای امنیتی", "حفاظت از اطلاعات و حریم خصوصی مشتریان؛ جلوگیری از دسترسی‌های غیرمجاز؛ محافظت از سفارش‌ها و اطلاعات فروشگاه؛ حفظ یکپارچگی داده‌ها و عملکرد سامانه؛ و بررسی و رسیدگی به رخدادهای امنیتی، اصول اصلی حفاظت در ELNAZ COLLECTION هستند."),
            ("دفاع چندلایه و کنترل‌های فنی", "کنترل‌های برنامه شامل محافظت CSRF برای فرم‌های مدیریتی، محدودیت نرخ درخواست در مسیرهای حساس، سیاست امنیت محتوا، محدودیت بارگذاری در قاب، جلوگیری از MIME sniffing و تنظیمات امن کوکی نشست است. این کنترل‌ها برای سخت‌ترکردن سوءاستفاده از مسیرهای وب به‌کار می‌روند."),
            ("حفاظت زیرساخت و ترافیک", "مقابله با حملات حجمی، DDoS، WAF و فیلتر ترافیک لبه شبکه به تنظیمات میزبان یا سرویس محافظتی وابسته است و باید جداگانه فعال و آزمایش شود؛ هیچ متن یا تغییر ظاهری به‌تنهایی جایگزین این لایه‌های زیرساختی نیست."),
            ("تعهد امنیتی و آزمون مجاز", "هیچ حمله‌ای مجوز دسترسی غیرمجاز ایجاد نمی‌کند. هیچ تلاش مخربی قابل توجیه نیست و هیچ دست‌کاری غیرمجازی بدون اهمیت تلقی نخواهد شد. فعالیت‌های مشکوک، در صورت وجود شواهد فنی، بررسی و مستندسازی می‌شوند. دسترسی‌های غیرمجازِ شناسایی‌شده برای مهار و مسدودسازی بررسی می‌شوند و موارد لازم از مسیرهای قانونی پیگیری خواهند شد. آزمون امنیتی فقط با مجوز صریح صاحب سامانه و در محدوده تعیین‌شده انجام می‌شود.\n\nما برای تخریب ساخته نشده‌ایم؛ برای ساختن، توسعه و محافظت از یک سامانه قدرتمند تلاش کرده‌ایم.\n\nتوسعه و کدنویسی: مسیح هکرینگ.\nELNAZ COLLECTION — SECURITY IS NOT A FEATURE. IT IS A PRIORITY.\nBUILT WITH PURPOSE. PROTECTED WITH PRIORITY.")
        ]
    },
    "about": {
        "title": "درباره الناز کالکشن", "eyebrow": "OUR STORY",
        "intro": "ELNAZ COLLECTION مجموعه‌ای برای انتخاب آگاهانه پوشاک زنانه، مردانه، لباس زیر و اکسسوری مو است.",
        "sections": [
            ("نگاه ما", "تمرکز فروشگاه بر ارائه اطلاعات روشن، انتخاب راحت و تجربه خرید منظم است."),
            ("پشتیبانی", "برای پرسش درباره محصولات و سفارش‌ها، از صفحه رسمی اینستاگرام elnazcollection.ir استفاده کنید.")
        ]
    }
}


@app.get("/pages/<slug>")
def info_page(slug):
    page = INFO_PAGES.get(slug)
    if not page:
        abort(404)
    return render_template("info_page.html", page=page, page_slug=slug, current_year=datetime.now(timezone.utc).year)


@app.get("/product/<slug>")
def product_page(slug):
    product = Product.query.filter_by(slug=slug, is_active=True).first_or_404()
    try:
        gallery = json.loads(product.gallery_json or "[]")
        variants = json.loads(product.variants_json or "{}")
    except (TypeError, ValueError):
        gallery, variants = [], {}
    if not isinstance(gallery, list):
        gallery = []
    gallery = [url for url in gallery[:12] if isinstance(url, str) and url.startswith("https://")]
    if not isinstance(variants, dict):
        variants = {}
    reviews = ProductReview.query.filter_by(product_id=product.id, status="approved").order_by(ProductReview.created_at.desc()).limit(30).all()
    review_count = ProductReview.query.filter_by(product_id=product.id, status="approved").count()
    average_rating = db.session.query(db.func.avg(ProductReview.rating)).filter_by(product_id=product.id, status="approved").scalar() or 0
    related_categories = [product.category]
    related_products = (Product.query.filter(
        Product.is_active.is_(True),
        Product.id != product.id,
        Product.category.in_(related_categories)
    ).order_by(
        Product.is_featured.desc(),
        (Product.stock_quantity > 0).desc(),
        Product.created_at.desc()
    ).limit(4).all())
    return render_template("product_page.html", product=product,
                           reviews=reviews, review_count=review_count, average_rating=round(float(average_rating), 1),
                           gallery=gallery[:12], related_products=related_products,
                           sizes=variants.get("sizes", []) if isinstance(variants.get("sizes", []), list) else [],
                           colors=variants.get("colors", []) if isinstance(variants.get("colors", []), list) else [])


@app.get("/size-guide")
def size_guide_page():
    return render_template("size_guide.html", current_year=datetime.now(timezone.utc).year)


@app.get("/robots.txt")
def robots():
    return "User-agent: *\nAllow: /\nDisallow: /admin\nSitemap: " + request.url_root.rstrip("/") + "/sitemap.xml\n", 200, {"Content-Type": "text/plain; charset=utf-8"}


@app.get("/sitemap.xml")
def sitemap():
    from flask import Response
    from xml.sax.saxutils import escape
    root = request.url_root.rstrip("/")
    urls = [root + "/", root + "/pages/shipping", root + "/pages/returns",
            root + "/pages/privacy", root + "/pages/terms", root + "/pages/about"]
    products = Product.query.filter_by(is_active=True).order_by(Product.created_at.desc()).all()
    entries = "".join("<url><loc>" + escape(url) + "</loc></url>" for url in urls)
    product_entries = []
    for product in products:
        loc = escape(root + url_for("product_page", slug=product.slug))
        lastmod = product.created_at
        if lastmod and lastmod.tzinfo is None:
            lastmod = lastmod.replace(tzinfo=timezone.utc)
        lastmod_text = lastmod.astimezone(timezone.utc).date().isoformat() if lastmod else ""
        modified = "<lastmod>" + lastmod_text + "</lastmod>" if lastmod_text else ""
        product_entries.append("<url><loc>" + loc + "</loc>" + modified + "</url>")
    entries += "".join(product_entries)
    xml = '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' + entries + '</urlset>'
    return Response(xml, mimetype="application/xml")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
