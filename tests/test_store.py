import json
import unittest
from datetime import datetime, timezone

from app import app, db, Product, Coupon, Order, LoyaltyAccount, ReturnRequest, OrderStatusEvent, SupportTicket, SupportMessage, ProductReview, CustomerAddress


class StoreApiTests(unittest.TestCase):
    def setUp(self):
        app.config.update(
            TESTING=True,
            SQLALCHEMY_DATABASE_URI="sqlite://",
            SESSION_COOKIE_SECURE=False,
            RATELIMIT_ENABLED=False,
        )
        self.app_context = app.app_context()
        self.app_context.push()
        db.drop_all()
        db.create_all()
        self.client = app.test_client()
        self.product = Product(
            sku="TEST-001",
            slug="test-product",
            title="محصول آزمایشی",
            category="women",
            description="توضیحات آزمایشی",
            price_toman=125000,
            image_url="https://example.com/product.jpg",
            variants_json=json.dumps({"sizes": ["S", "M"], "colors": ["مشکی", "کرم"]}, ensure_ascii=False),
            stock_quantity=4,
            is_active=True,
        )
        db.session.add(self.product)
        db.session.commit()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    def test_health_and_security_headers(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["database"], "ok")
        self.assertEqual(response.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(response.headers.get("X-Frame-Options"), "DENY")
        self.assertEqual(response.headers.get("Cross-Origin-Opener-Policy"), "same-origin")
        self.assertEqual(response.headers.get("Cross-Origin-Resource-Policy"), "same-origin")
        self.assertEqual(response.headers.get("X-Permitted-Cross-Domain-Policies"), "none")
        self.assertIn("frame-src 'none'", response.headers.get("Content-Security-Policy", ""))



    def test_security_information_page_and_developer_credit_render(self):
        response = self.client.get("/pages/security")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertIn("مرکز امنیت و سپر حفاظتی", page)
        self.assertIn("توسعه و کدنویسی: مسیح هکرینگ", page)
        self.assertIn("مجوز صریح صاحب سامانه", page)
        self.assertIn("مرکز امنیت و سپر حفاظتی", page)
        self.assertIn("دفاع چندلایه", page)
        self.assertIn("ZERO TOLERANCE", page)
        self.assertIn("تصور نکنید با اجرای حملات", page)
        self.assertIn("تیم توسعه", page)
        self.assertIn("BUILT WITH PURPOSE", page)
        self.assertIn("حملات DDoS", page)
        self.assertIn("دست‌کاری پایگاه داده", page)
        self.assertIn("SECURITY IS NOT A FEATURE", page)
        self.assertIn("مسیح هکرینگ", page)


    def test_experience_refinement_stylesheet_is_served_and_accessible(self):
        response = self.client.get("/static/css/experience-refinement.css")
        self.assertEqual(response.status_code, 200)
        css = response.get_data(as_text=True)
        self.assertIn(":focus-visible", css)
        self.assertIn("prefers-reduced-motion", css)
        self.assertIn("@media print", css)
        self.assertIn("env(safe-area-inset-bottom)", css)
        for path in ("/", "/customer", "/support", "/returns/request",
                     "/product/test-product", "/pages/security", "/size-guide", "/admin/login"):
            page = self.client.get(path)
            self.assertEqual(page.status_code, 200)
            self.assertIn("experience-refinement.css", page.get_data(as_text=True))


    def test_premium_experience_50_pack_and_storefront_state_guards(self):
        css_response = self.client.get("/static/css/premium-experience-50.css")
        self.assertEqual(css_response.status_code, 200)
        css = css_response.get_data(as_text=True)
        self.assertIn("/* 50 */", css)
        self.assertIn("prefers-reduced-motion", css)
        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        html = home.get_data(as_text=True)
        self.assertIn("premium-experience-50.css", html)
        script = self.client.get("/static/js/store.js")
        self.assertEqual(script.status_code, 200)
        js = script.get_data(as_text=True)
        self.assertIn("catalogRequestVersion", js)
        self.assertIn("productDialogRequestVersion", js)
        self.assertIn('window.addEventListener("storage"', js)
        self.assertIn('setAttribute("aria-expanded"', js)

    def test_admin_login_post_requires_csrf_token(self):
        response = self.client.post("/admin/login", data={
            "username": "not-a-real-user", "password": "not-a-real-password"
        })
        self.assertEqual(response.status_code, 400)

    def test_admin_login_page_sets_http_only_same_site_session_cookie(self):
        response = self.client.get("/admin/login")
        self.assertEqual(response.status_code, 200)
        cookie = response.headers.get("Set-Cookie", "")
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Lax", cookie)

    def test_catalog_price_availability_discount_and_sort_filters(self):
        discounted = Product(
            sku="SALE-001", slug="sale-product", title="محصول تخفیف‌دار",
            category="women", description="توضیحات", price_toman=80000,
            compare_at_toman=100000, stock_quantity=3, is_active=True
        )
        unavailable = Product(
            sku="OUT-001", slug="out-product", title="محصول ناموجود",
            category="women", description="توضیحات", price_toman=150000,
            stock_quantity=0, is_active=True
        )
        db.session.add_all([discounted, unavailable])
        db.session.commit()

        price = self.client.get("/api/v1/products?min_price=70000&max_price=90000")
        self.assertEqual([x["id"] for x in price.get_json()["items"]], [discounted.id])

        in_stock = self.client.get("/api/v1/products?availability=in_stock")
        self.assertEqual({x["id"] for x in in_stock.get_json()["items"]}, {self.product.id, discounted.id})

        out_stock = self.client.get("/api/v1/products?availability=out_of_stock")
        self.assertEqual([x["id"] for x in out_stock.get_json()["items"]], [unavailable.id])

        sale = self.client.get("/api/v1/products?discount_only=1")
        self.assertEqual([x["id"] for x in sale.get_json()["items"]], [discounted.id])

        alphabetical = self.client.get("/api/v1/products?sort=name_asc")
        titles = [x["title"] for x in alphabetical.get_json()["items"]]
        self.assertEqual(titles, sorted(titles))

    def test_catalog_search_prioritizes_title_matches(self):
        sku_match = Product(
            sku="MATCH-001", slug="sku-match", title="پیراهن ساده",
            category="women", description="ویژه", price_toman=100000,
            stock_quantity=1, is_active=True
        )
        title_match = Product(
            sku="OTHER-001", slug="title-match", title="پیراهن مجلسی",
            category="women", description="پیراهن", price_toman=110000,
            stock_quantity=1, is_active=True
        )
        db.session.add_all([sku_match, title_match])
        db.session.commit()
        response = self.client.get("/api/v1/products?q=پیراهن")
        items = response.get_json()["items"]
        self.assertEqual(items[0]["id"], title_match.id)


    def test_product_page_shows_purchase_tools_and_breadcrumb_schema(self):
        response = self.client.get("/product/test-product")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        self.assertIn('id="copyProductSku"', page)
        self.assertIn('id="shareProduct"', page)
        self.assertIn('id="productFavoriteToggle"', page)
        self.assertIn('id="productQuantity"', page)
        self.assertIn('id="productLiveTotal"', page)
        self.assertIn('"@type": "BreadcrumbList"', page)
        self.assertIn('href="/pages/shipping"', page)
        self.assertIn('href="/pages/returns"', page)

    def test_product_quantity_control_is_limited_to_real_stock(self):
        response = self.client.get("/product/test-product")
        self.assertIn(b'max="4"', response.data)
    def test_product_detail_returns_variants(self):
        response = self.client.get(f"/api/v1/products/{self.product.id}")
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data["variants"]["sizes"], ["S", "M"])
        self.assertEqual(data["variants"]["colors"], ["مشکی", "کرم"])

    def test_order_rejects_invalid_variant(self):
        response = self.client.post("/api/v1/orders", json={
            "customer_name": "مشتری آزمایشی",
            "phone": "09120000000",
            "province": "تهران",
            "city": "تهران",
            "address": "نشانی آزمایشی",
            "items": [{"product_id": self.product.id, "quantity": 1, "size": "XXL", "color": "مشکی"}],
        })
        self.assertEqual(response.status_code, 400)
        db.session.refresh(self.product)
        self.assertEqual(self.product.stock_quantity, 4)


    def test_duplicate_cart_lines_cannot_oversell_stock(self):
        response = self.client.post("/api/v1/orders", json={
            "customer_name": "مشتری آزمایشی",
            "phone": "۰۹۱۲۰۰۰۰۰۰۰",
            "province": "تهران",
            "city": "تهران",
            "address": "نشانی آزمایشی",
            "items": [
                {"product_id": self.product.id, "quantity": 3, "size": "S", "color": "مشکی"},
                {"product_id": self.product.id, "quantity": 3, "size": "M", "color": "کرم"},
            ],
        })
        self.assertEqual(response.status_code, 409)
        db.session.refresh(self.product)
        self.assertEqual(self.product.stock_quantity, 4)

    def test_product_page_and_policy_page_render(self):
        product = self.client.get("/product/test-product")
        self.assertEqual(product.status_code, 200)
        self.assertIn("محصول آزمایشی".encode(), product.data)
        self.assertIn(b"galleryCounter", product.data)
        self.assertIn(b"product-rating-link", product.data)
        self.assertIn("راهنمای سایز".encode(), product.data)
        self.assertIn(b"CUSTOMER VOICE", product.data)
        policy = self.client.get("/pages/privacy")
        self.assertEqual(policy.status_code, 200)
        self.assertIn("حریم خصوصی".encode(), policy.data)

    def test_coupon_applies_server_side_and_limits_phone_usage(self):
        coupon = Coupon(code="WELCOME10", discount_type="percent", discount_value=10,
                        minimum_subtotal_toman=100000, maximum_discount_toman=20000,
                        max_uses=5, per_phone_limit=1, is_active=True)
        db.session.add(coupon)
        db.session.commit()
        payload = {
            "customer_name": "مشتری آزمایشی", "phone": "09120000000",
            "province": "تهران", "city": "تهران", "address": "نشانی آزمایشی",
            "coupon_code": "welcome10",
            "items": [{"product_id": self.product.id, "quantity": 1, "size": "M", "color": "کرم"}],
        }
        response = self.client.post("/api/v1/orders", json=payload)
        self.assertEqual(response.status_code, 201)
        data = response.get_json()
        self.assertEqual(data["subtotal_toman"], 125000)
        self.assertEqual(data["discount_toman"], 12500)
        self.assertEqual(data["total_toman"], 112500)
        db.session.refresh(coupon)
        self.assertEqual(coupon.used_count, 1)
        repeated = self.client.post("/api/v1/orders", json=payload)
        self.assertEqual(repeated.status_code, 400)

    def test_loyalty_points_are_awarded_once_on_delivery(self):
        order = Order(
            order_number="ELN-LOYALTYTEST", customer_name="مشتری آزمایشی",
            phone="09120000000", province="تهران", city="تهران",
            address="نشانی آزمایشی", items_json="[]", total_toman=125000,
            subtotal_toman=125000, status="shipped"
        )
        db.session.add(order)
        db.session.commit()
        csrf = "test-csrf-token"
        with self.client.session_transaction() as session:
            session["owner_authenticated"] = True
            session["_csrf"] = csrf
        response = self.client.post(
            f"/admin/orders/{order.id}/status",
            data={"_csrf": csrf, "status": "delivered"},
            follow_redirects=False
        )
        self.assertEqual(response.status_code, 302)
        account = LoyaltyAccount.query.filter_by(phone="09120000000").first()
        self.assertIsNotNone(account)
        self.assertEqual(account.points, 12)
        response = self.client.post(
            f"/admin/orders/{order.id}/status",
            data={"_csrf": csrf, "status": "delivered"},
            follow_redirects=False
        )
        self.assertEqual(response.status_code, 302)
        db.session.refresh(account)
        self.assertEqual(account.points, 12)

    def test_order_reserves_stock_and_can_be_tracked(self):
        response = self.client.post("/api/v1/orders", json={
            "customer_name": "مشتری آزمایشی",
            "phone": "09120000000",
            "province": "تهران",
            "city": "تهران",
            "address": "نشانی خصوصی",
            "items": [{"product_id": self.product.id, "quantity": 2, "size": "M", "color": "کرم"}],
        })
        self.assertEqual(response.status_code, 201)
        order_number = response.get_json()["order_number"]
        db.session.refresh(self.product)
        self.assertEqual(self.product.stock_quantity, 2)

        tracked = self.client.post("/api/v1/orders/track", json={
            "order_number": order_number,
            "phone": "۰۹۱۲۰۰۰۰۰۰۰",
        })
        self.assertEqual(tracked.status_code, 200)
        self.assertEqual(tracked.get_json()["status"], "pending")
        self.assertNotIn("address", tracked.get_json())

        wrong_phone = self.client.post("/api/v1/orders/track", json={
            "order_number": order_number,
            "phone": "09121111111",
        })
        self.assertEqual(wrong_phone.status_code, 404)


    def test_return_request_requires_matching_order_and_shipped_order(self):
        order = Order(
            order_number="ELN-RETURN-001", customer_name="مشتری آزمایشی",
            phone="09120000000", province="تهران", city="تهران",
            address="نشانی آزمایشی", items_json="[]", total_toman=125000,
            subtotal_toman=125000, status="delivered"
        )
        db.session.add(order)
        db.session.commit()
        csrf = "return-form-csrf"
        with self.client.session_transaction() as session:
            session["_csrf"] = csrf

        wrong_phone = self.client.post("/returns/request", data={
            "_csrf": csrf, "order_number": order.order_number,
            "phone": "09121111111", "request_type": "return",
            "reason": "ایراد کالا", "item_details": "پیراهن آزمایشی",
        })
        self.assertEqual(wrong_phone.status_code, 200)
        self.assertEqual(ReturnRequest.query.count(), 0)

        valid = self.client.post("/returns/request", data={
            "_csrf": csrf, "order_number": order.order_number,
            "phone": "۰۹۱۲۰۰۰۰۰۰۰", "request_type": "exchange",
            "reason": "انتخاب سایز", "item_details": "پیراهن؛ سایز M به L",
        })
        self.assertEqual(valid.status_code, 302)
        record = ReturnRequest.query.one()
        self.assertEqual(record.status, "received")
        self.assertEqual(record.request_type, "exchange")
        events = OrderStatusEvent.query.filter_by(order_id=order.id).all()
        self.assertEqual(len(events), 1)
        self.assertIn("درخواست تعویض", events[0].title)
        tracked = self.client.post("/api/v1/orders/track", json={
            "order_number": order.order_number, "phone": order.phone
        })
        self.assertEqual(tracked.status_code, 200)
        self.assertEqual(tracked.get_json()["notifications"][0]["type"], "after_sales")

    def test_return_request_admin_workflow_enforces_transitions(self):
        order = Order(
            order_number="ELN-RETURN-002", customer_name="مشتری آزمایشی",
            phone="09120000000", province="تهران", city="تهران",
            address="نشانی آزمایشی", items_json="[]", total_toman=125000,
            subtotal_toman=125000, status="delivered"
        )
        db.session.add(order)
        db.session.flush()
        record = ReturnRequest(
            order_id=order.id, order_number=order.order_number,
            phone=order.phone, customer_name=order.customer_name,
            request_type="return", reason="ایراد کالا",
            item_details="پیراهن آزمایشی"
        )
        db.session.add(record)
        db.session.commit()
        csrf = "return-admin-csrf"
        with self.client.session_transaction() as session:
            session["owner_authenticated"] = True
            session["_csrf"] = csrf

        invalid = self.client.post(
            f"/admin/returns/{record.id}/update",
            data={"_csrf": csrf, "status": "completed", "admin_note": "بررسی"},
            follow_redirects=False
        )
        self.assertEqual(invalid.status_code, 302)
        db.session.refresh(record)
        self.assertEqual(record.status, "received")

        reviewing = self.client.post(
            f"/admin/returns/{record.id}/update",
            data={"_csrf": csrf, "status": "reviewing", "admin_note": "در حال بررسی"},
            follow_redirects=False
        )
        self.assertEqual(reviewing.status_code, 302)
        db.session.refresh(record)
        self.assertEqual(record.status, "reviewing")
        self.assertEqual(record.admin_note, "در حال بررسی")
        events = OrderStatusEvent.query.filter_by(order_id=order.id).order_by(
            OrderStatusEvent.id.asc()
        ).all()
        self.assertEqual(len(events), 1)
        self.assertIn("درخواست مرجوعی", events[0].title)
        tracked = self.client.post("/api/v1/orders/track", json={
            "order_number": order.order_number, "phone": order.phone
        })
        self.assertEqual(tracked.status_code, 200)
        notifications = tracked.get_json()["notifications"]
        self.assertEqual(len(notifications), 1)
        self.assertIn("در حال بررسی", notifications[0]["message"])
        self.assertNotIn("یادداشت داخلی", notifications[0]["message"])



    def test_shipment_details_publish_tracking_data_only_to_matching_order_customer(self):
        order = Order(
            order_number="ELN-SHIP-001", customer_name="مشتری آزمایشی",
            phone="09120000000", province="تهران", city="تهران",
            address="نشانی خصوصی", items_json="[]", total_toman=125000,
            subtotal_toman=125000, status="preparing"
        )
        db.session.add(order)
        db.session.commit()
        csrf = "shipment-admin-csrf"
        with self.client.session_transaction() as session:
            session["owner_authenticated"] = True
            session["_csrf"] = csrf

        invalid = self.client.post(
            f"/admin/orders/{order.id}/shipment",
            data={"_csrf": csrf, "shipping_provider": "پست",
                  "tracking_code": "123456", "tracking_url": "javascript:alert(1)"},
            follow_redirects=False
        )
        self.assertEqual(invalid.status_code, 302)
        db.session.refresh(order)
        self.assertEqual(order.status, "preparing")
        self.assertFalse(order.tracking_code)

        saved = self.client.post(
            f"/admin/orders/{order.id}/shipment",
            data={"_csrf": csrf, "shipping_provider": "شرکت پست",
                  "tracking_code": "123456789", "tracking_url": "https://tracking.example/123456789",
                  "delivery_note": "مرسوله تحویل شرکت پستی شد"},
            follow_redirects=False
        )
        self.assertEqual(saved.status_code, 302)
        db.session.refresh(order)
        self.assertEqual(order.status, "shipped")
        self.assertEqual(order.shipping_provider, "شرکت پست")
        self.assertEqual(order.tracking_code, "123456789")
        self.assertIsNotNone(order.shipped_at)

        tracked = self.client.post("/api/v1/orders/track", json={
            "order_number": order.order_number, "phone": order.phone
        })
        self.assertEqual(tracked.status_code, 200)
        data = tracked.get_json()
        self.assertEqual(data["shipping_provider"], "شرکت پست")
        self.assertEqual(data["tracking_code"], "123456789")
        self.assertEqual(data["tracking_url"], "https://tracking.example/123456789")
        self.assertEqual(data["delivery_note"], "مرسوله تحویل شرکت پستی شد")
        self.assertNotIn("address", data)

        wrong_phone = self.client.post("/api/v1/orders/track", json={
            "order_number": order.order_number, "phone": "09121111111"
        })
        self.assertEqual(wrong_phone.status_code, 404)

    def test_order_cannot_be_marked_shipped_without_shipment_record(self):
        order = Order(
            order_number="ELN-SHIP-002", customer_name="مشتری آزمایشی",
            phone="09120000000", province="تهران", city="تهران",
            address="نشانی خصوصی", items_json="[]", total_toman=125000,
            subtotal_toman=125000, status="preparing"
        )
        db.session.add(order)
        db.session.commit()
        csrf = "shipment-status-csrf"
        with self.client.session_transaction() as session:
            session["owner_authenticated"] = True
            session["_csrf"] = csrf
        response = self.client.post(
            f"/admin/orders/{order.id}/status",
            data={"_csrf": csrf, "status": "shipped"},
            follow_redirects=False
        )
        self.assertEqual(response.status_code, 302)
        db.session.refresh(order)
        self.assertEqual(order.status, "preparing")



    def test_customer_profile_requires_verified_order_and_saves_display_name(self):
        order = self._verified_customer_order()
        denied = self.client.post("/api/v1/customer/profile", json={
            "order_number": order.order_number, "phone": "09129999999",
            "display_name": "نام تازه"
        })
        self.assertEqual(denied.status_code, 403)
        accepted = self.client.post("/api/v1/customer/profile", json={
            "order_number": order.order_number, "phone": order.phone,
            "display_name": "  نام   نمایشی  "
        })
        self.assertEqual(accepted.status_code, 200)
        self.assertEqual(accepted.get_json()["display_name"], "نام نمایشی")
        account = LoyaltyAccount.query.filter_by(phone=order.phone).one()
        self.assertEqual(account.customer_name, "نام نمایشی")
        overview = self.client.post("/api/v1/customer/overview", json={
            "order_number": order.order_number, "phone": order.phone
        })
        self.assertEqual(overview.get_json()["customer_name"], "نام نمایشی")

    def test_customer_profile_rejects_short_names(self):
        order = self._verified_customer_order()
        response = self.client.post("/api/v1/customer/profile", json={
            "order_number": order.order_number, "phone": order.phone,
            "display_name": "A"
        })
        self.assertEqual(response.status_code, 400)
        self.assertIsNone(LoyaltyAccount.query.filter_by(phone=order.phone).first())

    def test_customer_overview_includes_delivered_spend_and_category_recommendations(self):
        delivered = Order(
            order_number="ELN-INSIGHT-001", customer_name="مشتری آزمایشی",
            phone="09120000000", province="تهران", city="تهران",
            address="نشانی اولیه آزمایشی",
            items_json=json.dumps([{"product_id": self.product.id, "title": self.product.title,
                                    "quantity": 2, "unit_price_toman": 125000}], ensure_ascii=False),
            total_toman=250000, subtotal_toman=250000, status="delivered"
        )
        pending = Order(
            order_number="ELN-INSIGHT-002", customer_name="مشتری آزمایشی",
            phone="09120000000", province="تهران", city="تهران",
            address="نشانی اولیه آزمایشی", items_json="[]",
            total_toman=900000, subtotal_toman=900000, status="pending"
        )
        recommended = Product(
            sku="TEST-REC-002", slug="test-recommendation", title="پیشنهاد مرتبط",
            category=self.product.category, description="محصول پیشنهادی",
            price_toman=99000, image_url="https://example.com/recommendation.jpg",
            variants_json="{}", stock_quantity=3, is_active=True, is_featured=True
        )
        db.session.add_all([delivered, pending, recommended])
        db.session.commit()
        response = self.client.post("/api/v1/customer/overview", json={
            "order_number": delivered.order_number, "phone": delivered.phone
        })
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data["insights"]["delivered_order_count"], 1)
        self.assertEqual(data["insights"]["lifetime_spend_toman"], 250000)
        self.assertEqual(data["insights"]["average_delivered_order_toman"], 250000)
        self.assertEqual(data["insights"]["favorite_category"], self.product.category)
        self.assertIn(recommended.slug, [item["slug"] for item in data["recommendations"]])
        self.assertEqual(data["phone_masked"], "*******0000")

    def _verified_customer_order(self, phone="09120000000"):
        order = Order(
            order_number="ELN-ADDRESS-001", customer_name="مشتری آزمایشی",
            phone=phone, province="تهران", city="تهران",
            address="نشانی اولیه آزمایشی", items_json="[]", total_toman=100000,
            subtotal_toman=100000, status="pending"
        )
        db.session.add(order)
        db.session.commit()
        return order

    def test_customer_addresses_require_matching_order_and_phone(self):
        self._verified_customer_order()
        response = self.client.post("/api/v1/customer/addresses", json={
            "order_number": "ELN-ADDRESS-001", "phone": "09129999999",
            "label": "خانه", "province": "تهران", "city": "تهران",
            "address": "خیابان آزمایشی، پلاک ۱"
        })
        self.assertEqual(response.status_code, 403)
        self.assertEqual(CustomerAddress.query.count(), 0)

    def test_customer_address_create_update_default_and_delete(self):
        self._verified_customer_order()
        credentials = {"order_number": "ELN-ADDRESS-001", "phone": "09120000000"}
        payload = {**credentials, "label": "خانه", "province": "تهران",
                   "city": "تهران", "address": "خیابان نمونه، کوچه اول، پلاک ۱۲",
                   "postal_code": "۱۲۳۴۵۶۷۸۹۰"}
        created = self.client.post("/api/v1/customer/addresses", json=payload)
        self.assertEqual(created.status_code, 201)
        first = created.get_json()["address"]
        self.assertTrue(first["is_default"])
        self.assertEqual(first["postal_code"], "1234567890")

        second = self.client.post("/api/v1/customer/addresses", json={
            **credentials, "label": "محل کار", "province": "البرز",
            "city": "کرج", "address": "خیابان دوم، پلاک ۸"
        })
        self.assertEqual(second.status_code, 201)
        second_address = second.get_json()["address"]
        self.assertFalse(second_address["is_default"])

        updated = self.client.post("/api/v1/customer/addresses", json={
            **credentials, **second_address, "address_id": second_address["id"],
            "label": "دفتر کار", "province": "البرز", "city": "کرج",
            "address": "خیابان سوم، پلاک ۹", "is_default": True
        })
        self.assertEqual(updated.status_code, 200)
        db.session.refresh(CustomerAddress.query.get(first["id"]))
        self.assertFalse(CustomerAddress.query.get(first["id"]).is_default)
        self.assertTrue(CustomerAddress.query.get(second_address["id"]).is_default)

        deleted = self.client.delete(
            f"/api/v1/customer/addresses/{second_address['id']}", json=credentials
        )
        self.assertEqual(deleted.status_code, 200)
        remaining = CustomerAddress.query.filter_by(phone=credentials["phone"]).one()
        self.assertTrue(remaining.is_default)

    def test_customer_address_limit_and_postal_code_validation(self):
        self._verified_customer_order()
        credentials = {"order_number": "ELN-ADDRESS-001", "phone": "09120000000"}
        for index in range(5):
            response = self.client.post("/api/v1/customer/addresses", json={
                **credentials, "label": f"نشانی {index}", "province": "تهران",
                "city": "تهران", "address": f"خیابان نمونه، پلاک {index}",
            })
            self.assertEqual(response.status_code, 201)
        over_limit = self.client.post("/api/v1/customer/addresses", json={
            **credentials, "label": "اضافی", "province": "تهران",
            "city": "تهران", "address": "خیابان نمونه، پلاک ۶"
        })
        self.assertEqual(over_limit.status_code, 409)
        invalid_postal = self.client.post("/api/v1/customer/addresses", json={
            **credentials, "label": "نشانی", "province": "تهران",
            "city": "تهران", "address": "خیابان نمونه، پلاک ۷",
            "postal_code": "123"
        })
        self.assertEqual(invalid_postal.status_code, 400)
        self.assertEqual(CustomerAddress.query.count(), 5)

    def test_customer_overview_includes_only_verified_phone_addresses(self):
        order = self._verified_customer_order()
        address = CustomerAddress(
            phone=order.phone, label="خانه", province="تهران", city="تهران",
            address="نشانی محرمانه آزمایشی", postal_code="1234567890",
            is_default=True
        )
        db.session.add(address)
        db.session.commit()
        response = self.client.post("/api/v1/customer/overview", json={
            "order_number": order.order_number, "phone": order.phone
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["addresses"][0]["label"], "خانه")

    def test_customer_order_notifications_follow_status_changes_without_exposing_private_data(self):
        order = Order(
            order_number="ELN-NOTIFY-001", customer_name="مشتری آزمایشی",
            phone="09120000000", province="تهران", city="تهران",
            address="نشانی کاملاً خصوصی", items_json="[]", total_toman=125000,
            subtotal_toman=125000, status="pending"
        )
        db.session.add(order)
        db.session.flush()
        from app import record_order_event
        record_order_event(order, "created", "سفارش ثبت شد", "درخواست خرید شما ثبت شد.")
        db.session.commit()

        csrf = "notification-test-csrf"
        with self.client.session_transaction() as session:
            session["owner_authenticated"] = True
            session["_csrf"] = csrf
        changed = self.client.post(
            f"/admin/orders/{order.id}/status",
            data={"_csrf": csrf, "status": "confirmed"},
            follow_redirects=False
        )
        self.assertEqual(changed.status_code, 302)
        db.session.refresh(order)
        self.assertEqual(order.status, "confirmed")
        self.assertEqual(OrderStatusEvent.query.filter_by(order_id=order.id).count(), 2)

        response = self.client.post("/api/v1/orders/track", json={
            "order_number": order.order_number, "phone": order.phone
        })
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(len(data["notifications"]), 2)
        self.assertEqual(data["notifications"][-1]["title"], "وضعیت سفارش تغییر کرد")
        self.assertNotIn("address", data)
        self.assertNotIn("نشانی کاملاً خصوصی", json.dumps(data, ensure_ascii=False))

        wrong_phone = self.client.post("/api/v1/orders/track", json={
            "order_number": order.order_number, "phone": "09121111111"
        })
        self.assertEqual(wrong_phone.status_code, 404)



    def test_customer_support_ticket_requires_matching_phone(self):
        created = self.client.post("/api/v1/support/tickets", json={
            "customer_name": "مشتری تست", "phone": "۰۹۱۲۰۰۰۰۰۰۰",
            "subject": "پیگیری سفارش", "category": "order", "message": "سلام، وضعیت سفارش من چیست؟"
        })
        self.assertEqual(created.status_code, 201)
        ticket_number = created.get_json()["ticket_number"]
        wrong = self.client.post("/api/v1/support/tickets/lookup", json={
            "ticket_number": ticket_number, "phone": "09121111111"
        })
        self.assertEqual(wrong.status_code, 404)
        found = self.client.post("/api/v1/support/tickets/lookup", json={
            "ticket_number": ticket_number, "phone": "09120000000"
        })
        self.assertEqual(found.status_code, 200)
        self.assertEqual(len(found.get_json()["messages"]), 1)

    def test_admin_support_reply_is_owner_only_and_visible_to_customer(self):
        ticket = SupportTicket(ticket_number="ELN-SUP-TEST0001", customer_name="مشتری تست",
                               phone="09120000000", subject="سؤال", category="general")
        db.session.add(ticket)
        db.session.flush()
        db.session.add(SupportMessage(ticket_id=ticket.id, sender="customer", message="سؤال مشتری"))
        db.session.commit()
        denied = self.client.post(f"/admin/support/{ticket.id}/reply",
                                  data={"_csrf": "missing", "message": "پاسخ"})
        self.assertIn(denied.status_code, (302, 400))
        csrf = "support-test-csrf"
        with self.client.session_transaction() as session:
            session["owner_authenticated"] = True
            session["_csrf"] = csrf
        saved = self.client.post(f"/admin/support/{ticket.id}/reply",
                                 data={"_csrf": csrf, "message": "پاسخ مدیر", "status": "answered"})
        self.assertEqual(saved.status_code, 302)
        lookup = self.client.post("/api/v1/support/tickets/lookup", json={
            "ticket_number": ticket.ticket_number, "phone": ticket.phone
        })
        self.assertEqual(lookup.status_code, 200)
        self.assertEqual(lookup.get_json()["status"], "answered")
        self.assertEqual(lookup.get_json()["messages"][-1]["sender"], "admin")


    def test_product_review_requires_delivered_matching_purchase_and_moderation(self):
        order = Order(
            order_number="ELN-REVIEW-001", customer_name="خریدار آزمایشی",
            phone="09120000000", province="تهران", city="تهران",
            address="نشانی خصوصی", items_json=json.dumps([{"product_id": self.product.id}]),
            total_toman=125000, subtotal_toman=125000, status="delivered"
        )
        db.session.add(order)
        db.session.commit()
        payload = {"order_number": order.order_number, "phone": "۰۹۱۲۰۰۰۰۰۰۰",
                   "rating": 5, "body": "کیفیت محصول مناسب بود."}
        wrong = self.client.post(f"/api/v1/products/{self.product.id}/reviews",
                                 json={**payload, "phone": "09121111111"})
        self.assertEqual(wrong.status_code, 403)
        created = self.client.post(f"/api/v1/products/{self.product.id}/reviews", json=payload)
        self.assertEqual(created.status_code, 201)
        review = ProductReview.query.one()
        self.assertEqual(review.status, "pending")
        duplicate = self.client.post(f"/api/v1/products/{self.product.id}/reviews", json=payload)
        self.assertEqual(duplicate.status_code, 409)
        hidden = self.client.get("/product/test-product")
        self.assertNotIn("کیفیت محصول مناسب بود.".encode(), hidden.data)
        csrf = "review-test-csrf"
        with self.client.session_transaction() as session:
            session["owner_authenticated"] = True
            session["_csrf"] = csrf
        approved = self.client.post(f"/admin/reviews/{review.id}/moderate",
                                    data={"_csrf": csrf, "status": "approved"})
        self.assertEqual(approved.status_code, 302)
        visible = self.client.get("/product/test-product")
        self.assertIn("کیفیت محصول مناسب بود.".encode(), visible.data)


    def test_size_guide_page_renders(self):
        response = self.client.get("/size-guide")
        self.assertEqual(response.status_code, 200)
        self.assertIn("راهنمای انتخاب".encode(), response.data)

    def test_customer_pages_render(self):
        for path in ["/support", "/size-guide", "/pages/returns", "/returns/request"]:
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)

    def test_admin_order_filters_dates_sort_and_filtered_csv(self):
        rows = [
            Order(order_number="ELN-OLD-001", customer_name="مشتری قدیمی",
                  phone="09121111111", province="تهران", city="تهران",
                  address="نشانی یک", postal_code="1111111111",
                  items_json="[]", total_toman=100000, subtotal_toman=100000,
                  discount_toman=0, shipping_toman=0, status="pending",
                  created_at=datetime(2026, 2, 1, 10, 0, tzinfo=timezone.utc)),
            Order(order_number="ELN-NEW-002", customer_name="مشتری جدید",
                  phone="09122222222", province="البرز", city="کرج",
                  address="نشانی دو", postal_code="2222222222",
                  items_json="[]", total_toman=250000, subtotal_toman=270000,
                  discount_toman=20000, shipping_toman=0, status="preparing",
                  created_at=datetime(2026, 2, 3, 10, 0, tzinfo=timezone.utc)),
            Order(order_number="ELN-NEW-003", customer_name="مشتری سوم",
                  phone="09123333333", province="تهران", city="تهران",
                  address="نشانی سه", postal_code="3333333333",
                  items_json="[]", total_toman=180000, subtotal_toman=180000,
                  discount_toman=0, shipping_toman=0, status="pending",
                  created_at=datetime(2026, 2, 4, 10, 0, tzinfo=timezone.utc)),
        ]
        db.session.add_all(rows)
        db.session.commit()
        with self.client.session_transaction() as session:
            session["owner_authenticated"] = True
            session["_csrf"] = "admin-orders-filter-csrf"

        response = self.client.get(
            "/admin/orders?q=کرج&date_from=2026-02-02&date_to=2026-02-03&sort=highest"
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"ELN-NEW-002", response.data)
        self.assertNotIn(b"ELN-OLD-001", response.data)
        self.assertIn("مجموع مبلغ سفارش‌ها".encode(), response.data)
        self.assertIn("هزینه ارسال".encode(), response.data)

        exported = self.client.get(
            "/admin/orders/export.csv?q=کرج&date_from=2026-02-02&date_to=2026-02-03&sort=highest"
        )
        self.assertEqual(exported.status_code, 200)
        self.assertIn(b"ELN-NEW-002", exported.data)
        self.assertNotIn(b"ELN-NEW-003", exported.data)
        self.assertIn(b"subtotal_toman", exported.data)
        self.assertIn(b"discount_toman", exported.data)

    def test_admin_catalog_filters_and_filtered_export(self):
        second = Product(
            sku="TEST-002", slug="test-product-two", title="مانتو کرم",
            category="women", description="محصول دوم", price_toman=450000,
            image_url="https://example.com/two.jpg", variants_json="{}",
            stock_quantity=2, is_active=True, is_featured=True
        )
        third = Product(
            sku="TEST-003", slug="test-product-three", title="اکسسوری مو",
            category="hair_accessories", description="محصول سوم", price_toman=90000,
            image_url="https://example.com/three.jpg", variants_json="{}",
            stock_quantity=0, is_active=False, is_featured=False
        )
        db.session.add_all([second, third])
        db.session.commit()
        with self.client.session_transaction() as session:
            session["owner_authenticated"] = True
            session["_csrf"] = "catalog-filter-csrf"

        response = self.client.get(
            "/admin/products?category=women&stock=low&featured=yes&sort=price_high"
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"TEST-002", response.data)
        self.assertNotIn(b"TEST-003", response.data)
        self.assertIn("موجودی کم".encode(), response.data)
        self.assertIn("محصول ویژه".encode(), response.data)

        exported = self.client.get(
            "/admin/products/export.csv?category=women&stock=low&featured=yes"
        )
        self.assertEqual(exported.status_code, 200)
        self.assertIn(b"TEST-002", exported.data)
        self.assertNotIn(b"TEST-003", exported.data)

    def test_admin_catalog_bulk_actions_are_csrf_protected(self):
        denied = self.client.post("/admin/products/bulk", data={
            "action": "publish", "product_ids": [str(self.product.id)]
        })
        self.assertEqual(denied.status_code, 400)
        self.assertTrue(self.product.is_active)
        self.assertFalse(self.product.is_featured)

        with self.client.session_transaction() as session:
            session["owner_authenticated"] = True
            session["_csrf"] = "catalog-bulk-csrf"
        changed = self.client.post("/admin/products/bulk", data={
            "_csrf": "catalog-bulk-csrf", "action": "feature",
            "product_ids": [str(self.product.id)]
        })
        self.assertEqual(changed.status_code, 302)
        db.session.refresh(self.product)
        self.assertTrue(self.product.is_featured)

    def test_customer_center_page_renders(self):
        response = self.client.get("/customer")
        self.assertEqual(response.status_code, 200)
        self.assertIn("مرکز مشتریان".encode(), response.data)
        self.assertIn(b"customerAccessForm", response.data)
        self.assertIn(b"customerDashboard", response.data)

    def test_customer_overview_requires_matching_order_and_phone(self):
        order = Order(
            order_number="ELN-CUSTOMER-001", customer_name="مشتری نمونه",
            phone="09120000000", province="تهران", city="تهران",
            address="نشانی خصوصی", items_json=json.dumps([{
                "product_id": self.product.id, "title": self.product.title,
                "quantity": 2, "unit_price_toman": 125000, "size": "M", "color": "کرم"
            }], ensure_ascii=False),
            total_toman=250000, subtotal_toman=250000, status="shipped",
            tracking_code="POST-12345", shipping_provider="شرکت حمل آزمایشی"
        )
        db.session.add(order)
        db.session.flush()
        db.session.add(OrderStatusEvent(
            order_id=order.id, event_type="status", title="سفارش ارسال شد",
            message="مرسوله تحویل شرکت حمل شد.", customer_visible=True
        ))
        db.session.add(ReturnRequest(
            order_id=order.id, order_number=order.order_number, phone=order.phone,
            customer_name=order.customer_name, request_type="return",
            reason="تغییر نظر", item_details="محصول آزمایشی"
        ))
        db.session.add(SupportTicket(
            ticket_number="ELN-SUP-TEST001", customer_name=order.customer_name,
            phone=order.phone, subject="پیگیری سفارش", category="order"
        ))
        db.session.add(LoyaltyAccount(
            phone=order.phone, customer_name=order.customer_name,
            points=35, lifetime_points=120
        ))
        db.session.commit()

        denied = self.client.post("/api/v1/customer/overview", json={
            "order_number": order.order_number, "phone": "09129999999"
        })
        self.assertEqual(denied.status_code, 404)

        response = self.client.post("/api/v1/customer/overview", json={
            "order_number": order.order_number, "phone": "۰۹۱۲۰۰۰۰۰۰۰"
        })
        self.assertEqual(response.status_code, 200)
        data = response.get_json()
        self.assertEqual(data["customer_name"], "مشتری نمونه")
        self.assertEqual(data["order_count"], 1)
        self.assertEqual(data["orders"][0]["tracking_code"], "POST-12345")
        self.assertEqual(data["orders"][0]["items"][0]["quantity"], 2)
        self.assertEqual(data["orders"][0]["events"][0]["title"], "سفارش ارسال شد")
        self.assertEqual(data["returns"][0]["status_label"], "ثبت‌شده")
        self.assertEqual(data["tickets"][0]["ticket_number"], "ELN-SUP-TEST001")
        self.assertEqual(data["loyalty"]["points"], 35)


    def test_luxury_homepage_redesign_uses_editorial_hero_and_real_catalog_products(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        page = response.get_data(as_text=True)
        for marker in (
            'hero-luxury', 'homeHeroTitle', 'heroFeatureProducts',
            'heroVisualFallback', 'collection-manifesto',
            'homepage-luxury-50.css', 'id="category-edit"',
        ):
            self.assertIn(marker, page)
        self.assertNotIn('activation-section', page)
        self.assertNotIn('style-editorial-section', page)
        css = self.client.get("/static/css/homepage-luxury-50.css")
        self.assertEqual(css.status_code, 200)
        styles = css.get_data(as_text=True)
        self.assertIn("/* 50", styles)
        self.assertIn("prefers-reduced-motion", styles)
        script = self.client.get("/static/js/store.js").get_data(as_text=True)
        self.assertIn("function renderHeroHighlights()", script)
        self.assertIn('data-hero-product', script)
        self.assertIn('openProduct(Number(button.dataset.heroProduct))', script)


    def test_database_backup_is_owner_only_complete_json_and_not_cached(self):
        denied = self.client.get("/admin/backup")
        self.assertEqual(denied.status_code, 302)
        with self.client.session_transaction() as owner_session:
            owner_session["owner_authenticated"] = True
        response = self.client.get("/admin/backup")
        self.assertEqual(response.status_code, 200)
        self.assertIn("application/json", response.content_type)
        self.assertIn("no-store", response.headers.get("Cache-Control", ""))
        self.assertIn("attachment;", response.headers.get("Content-Disposition", ""))
        backup = response.get_json()
        self.assertEqual(backup["format"], "elnaz-collection-database-backup")
        self.assertEqual(backup["format_version"], 1)
        self.assertIn("product", backup["tables"])
        self.assertEqual(backup["table_counts"]["product"], 1)
        self.assertEqual(backup["tables"]["product"][0]["sku"], "TEST-001")
        settings = self.client.get("/admin/settings")
        self.assertEqual(settings.status_code, 200)
        settings_html = settings.get_data(as_text=True)
        self.assertIn("admin/backup", settings_html)
        self.assertIn("اطلاعات ورود مدیر", settings_html)
        self.assertIn("کوکی امن HTTPS", settings_html)


    def test_homepage_category_discovery_section(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"category-editorial", response.data)
        self.assertIn(b"category-feature-women", response.data)
        self.assertIn(b"category-feature-hair", response.data)


    def test_cart_drawer_has_clear_control_and_accessible_expanded_state(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'id="clearCartButton"', response.data)
        self.assertIn(b'aria-controls="cartDrawer"', response.data)
        script = self.client.get("/static/js/store.js").get_data(as_text=True)
        for marker in ["function clearCart()", "cart-is-open", "cartReturnFocus", "در حال بررسی قیمت و موجودی لحظه‌ای"]:
            self.assertIn(marker, script)

    def test_cart_precheckout_refreshes_prices_and_stock(self):
        response = self.client.get("/static/js/store.js")
        script = response.get_data(as_text=True)
        self.assertIn('fetch("/api/v1/products/"+id)', script)
        self.assertIn("priceChanged", script)
        self.assertIn("موجودی", script)
        self.assertIn("function renderCart()", script)
        self.assertIn("cart-stock-note", script)

    def test_cart_and_checkout_experience_markup(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        for marker in [
            b"cartSummaryNote", b"checkoutReviewItems", b"checkoutReviewTotal",
            "اطلاعات تحویل سفارش".encode(), "اعتبار کد تخفیف".encode(),
            "پرداخت آنلاین هنوز فعال نیست".encode()
        ]:
            self.assertIn(marker, response.data)

    def test_cart_checkout_script_has_order_review_and_tracking_shortcut(self):
        response = self.client.get("/static/js/store.js")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"function renderCheckoutReview", response.data)
        self.assertIn("پیگیری همین سفارش".encode(), response.data)
        self.assertIn(b"aria-label", response.data)


    def test_product_page_gallery_lightbox_controls_and_accessibility(self):
        response = self.client.get("/product/test-product")
        self.assertEqual(response.status_code, 200)
        for marker in [
            b"openProductLightbox", b"productLightbox", b"lightboxPrev",
            b"lightboxNext", b"closeProductLightbox", b"aria-pressed",
            b"zoom-hint", b"ArrowLeft"
        ]:
            self.assertIn(marker, response.data)


    def test_product_page_shows_only_active_related_products_from_same_category(self):
        same_category = Product(
            sku="TEST-RELATED-1", slug="related-women-1", title="مانتو مکمل",
            category="women", description="محصول مرتبط", price_toman=210000,
            image_url="https://example.com/related.jpg", stock_quantity=3,
            is_active=True, is_featured=True
        )
        other_category = Product(
            sku="TEST-RELATED-2", slug="related-men-1", title="پیراهن مردانه",
            category="men", description="دسته دیگر", price_toman=190000,
            stock_quantity=5, is_active=True
        )
        hidden = Product(
            sku="TEST-RELATED-3", slug="related-hidden", title="محصول پنهان",
            category="women", description="منتشرنشده", price_toman=100000,
            stock_quantity=5, is_active=False
        )
        db.session.add_all([same_category, other_category, hidden])
        db.session.commit()
        response = self.client.get("/product/test-product")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"related-women-1", response.data)
        self.assertNotIn(b"related-men-1", response.data)
        self.assertNotIn(b"related-hidden", response.data)
        self.assertNotIn(b"test-product\"", response.data.split(b"related-products", 1)[-1])


    def test_product_page_has_canonical_social_and_structured_seo(self):
        response = self.client.get("/product/test-product?utm_source=campaign")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b'<link rel="canonical" href="http://localhost/product/test-product">', response.data)
        self.assertIn(b'property="og:url"', response.data)
        self.assertIn(b'name="twitter:card"', response.data)
        self.assertIn(b'"@type": "Product"', response.data)
        self.assertIn(b'"priceCurrency": "IRR"', response.data)
        self.assertIn(b'"availability": "https://schema.org/InStock"', response.data)

    def test_sitemap_includes_active_product_and_lastmod(self):
        response = self.client.get("/sitemap.xml")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"/product/test-product", response.data)
        self.assertIn(b"<lastmod>", response.data)

    def test_sitemap_lists_each_active_product_once_and_excludes_inactive(self):
        hidden = Product(
            sku="SITEMAP-HIDDEN", slug="sitemap-hidden", title="محصول پنهان",
            category="women", description="منتشرنشده", price_toman=99000,
            stock_quantity=0, is_active=False
        )
        visible = Product(
            sku="SITEMAP-VISIBLE", slug="sitemap-visible", title="محصول فعال",
            category="men", description="منتشرشده", price_toman=119000,
            stock_quantity=2, is_active=True
        )
        db.session.add_all([hidden, visible])
        db.session.commit()
        response = self.client.get("/sitemap.xml")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data.count(b"/product/test-product"), 1)
        self.assertEqual(response.data.count(b"/product/sitemap-visible"), 1)
        self.assertNotIn(b"/product/sitemap-hidden", response.data)

    def test_underwear_related_products_do_not_mix_legacy_kids_category(self):
        underwear = Product(
            sku="UNDERWEAR-RELATED", slug="underwear-related", title="لباس زیر مرتبط",
            category="underwear", description="هم‌دسته", price_toman=89000,
            stock_quantity=2, is_active=True
        )
        legacy_kids = Product(
            sku="KIDS-LEGACY", slug="kids-legacy", title="محصول دسته قدیمی",
            category="kids", description="دسته قدیمی", price_toman=79000,
            stock_quantity=2, is_active=True
        )
        current = Product(
            sku="UNDERWEAR-CURRENT", slug="underwear-current", title="لباس زیر اصلی",
            category="underwear", description="محصول اصلی", price_toman=99000,
            stock_quantity=2, is_active=True
        )
        db.session.add_all([underwear, legacy_kids, current])
        db.session.commit()
        response = self.client.get("/product/underwear-current")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"underwear-related", response.data)
        self.assertNotIn(b"kids-legacy", response.data)

    def test_owner_audit_warns_after_three_failed_logins_within_one_hour(self):
        from app import AuditLog
        from datetime import timedelta
        now = datetime.now(timezone.utc)
        for n in range(3):
            db.session.add(AuditLog(action="login_failed", entity_type="admin",
                                    details="failed login", created_at=now - timedelta(minutes=n)))
        db.session.commit()
        with self.client.session_transaction() as session:
            session["owner_authenticated"] = True
        response = self.client.get("/admin/audit")
        self.assertEqual(response.status_code, 200)
        self.assertIn("فعالیت مشکوک".encode(), response.data)
        self.assertIn(b">3<", response.data)

    def test_customer_pages_load_unified_premium_styles(self):
        for path in ("/customer", "/support", "/size-guide", "/pages/security"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, path)
            self.assertIn(b"elnaz-global-premium.css", response.data, path)

    def test_admin_pages_load_private_premium_console_styles(self):
        response = self.client.get("/admin/login")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"admin-fuchsia-premium.css", response.data)
        self.assertIn(b"PRIVATE OWNER ACCESS", response.data)

    def test_unified_premium_stylesheets_are_served(self):
        for path, marker in (
            ("/static/css/elnaz-global-premium.css", b"--el-pink:#f01891"),
            ("/static/css/admin-fuchsia-premium.css", b"--adm-pink:#f01891"),
        ):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, path)
            self.assertIn(marker, response.data, path)

    def test_original_brand_assets_are_served_and_used(self):
        for path in ("/static/images/elnaz-original-logo.webp", "/static/images/elnaz-hero-campaign.webp"):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 200, path)
            self.assertGreater(len(response.data), 1000, path)
        homepage = self.client.get("/")
        self.assertIn(b"images/elnaz-original-logo.webp", homepage.data)
        self.assertIn(b"images/elnaz-hero-campaign.webp", homepage.data)

if __name__ == "__main__":
    unittest.main()


class HomepageAndSecurityRegressionTests(unittest.TestCase):
    def setUp(self):
        app.config.update(TESTING=True, SQLALCHEMY_DATABASE_URI='sqlite://', SESSION_COOKIE_SECURE=False, RATELIMIT_ENABLED=False)
        self.ctx=app.app_context(); self.ctx.push(); db.drop_all(); db.create_all(); self.client=app.test_client()
    def tearDown(self):
        db.session.remove(); db.drop_all(); self.ctx.pop()
    def test_homepage_uses_fuchsia_flagship_styles_and_valid_shop_section(self):
        response=self.client.get('/')
        self.assertEqual(response.status_code,200)
        self.assertIn(b'elnaz-fuchsia-flagship.css',response.data)
        self.assertIn(b'id="shop"',response.data)
        self.assertNotIn(b'<section class="section shop-section"    <section',response.data)
    def test_fuchsia_flagship_stylesheet_is_served(self):
        response=self.client.get('/static/css/elnaz-fuchsia-flagship.css')
        self.assertEqual(response.status_code,200)
        self.assertIn(b'#f01891',response.data)
    def test_security_information_page_includes_sabotage_and_intrusion_notice(self):
        response=self.client.get('/pages/security')
        self.assertEqual(response.status_code,200)
        self.assertIn('پیام مستقیم به خرابکاران'.encode(),response.data)
        self.assertIn('مسیح هکرینگ'.encode(),response.data)


class AuditExportRegressionTests(unittest.TestCase):
    def setUp(self):
        app.config.update(TESTING=True, SQLALCHEMY_DATABASE_URI="sqlite://",
                          SESSION_COOKIE_SECURE=False, RATELIMIT_ENABLED=False)
        self.ctx = app.app_context()
        self.ctx.push()
        db.drop_all()
        db.create_all()
        self.client = app.test_client()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def test_audit_export_requires_owner_session(self):
        response = self.client.get("/admin/audit/export.csv")
        self.assertIn(response.status_code, (302, 401))

    def test_audit_export_is_csv_no_store_and_spreadsheet_safe(self):
        from app import AuditLog
        db.session.add(AuditLog(action="login_failed", entity_type="admin",
                                entity_id="1", details="=HYPERLINK(\\\"https://bad.example\\\")"))
        db.session.commit()
        with self.client.session_transaction() as session:
            session["owner_authenticated"] = True
        response = self.client.get("/admin/audit/export.csv?days=all")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response.content_type)
        self.assertIn("no-store", response.headers.get("Cache-Control", ""))
        self.assertIn(b"'=HYPERLINK", response.data)
        self.assertIn(b"login_failed", response.data)

    def test_audit_export_rejects_unknown_period(self):
        with self.client.session_transaction() as session:
            session["owner_authenticated"] = True
        response = self.client.get("/admin/audit/export.csv?days=999")
        self.assertEqual(response.status_code, 400)


class BackupRestoreRegressionTests(unittest.TestCase):
    def setUp(self):
        import io
        self.io = io
        app.config.update(TESTING=True, SQLALCHEMY_DATABASE_URI="sqlite://",
                          SESSION_COOKIE_SECURE=False, RATELIMIT_ENABLED=False)
        self.ctx = app.app_context()
        self.ctx.push()
        db.drop_all()
        db.create_all()
        self.client = app.test_client()
        with self.client.session_transaction() as session:
            session["owner_authenticated"] = True
            session["_csrf"] = "restore-test-csrf"

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def test_backup_restore_page_is_owner_only_and_has_confirmed_form(self):
        with self.client.session_transaction() as session:
            session.pop("owner_authenticated", None)
        denied = self.client.get("/admin/backup/restore")
        self.assertEqual(denied.status_code, 302)
        with self.client.session_transaction() as session:
            session["owner_authenticated"] = True
        response = self.client.get("/admin/backup/restore")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"confirm_restore", response.data)
        self.assertIn(b"_csrf", response.data)

    def test_valid_backup_restores_database_transactionally(self):
        from app import Product
        product = Product(sku="RESTORE-1", slug="restore-one", title="محصول بازیابی",
                          category="women", description="snapshot", price_toman=125000,
                          stock_quantity=7, is_active=True)
        db.session.add(product)
        db.session.commit()
        snapshot = self.client.get("/admin/backup")
        self.assertEqual(snapshot.status_code, 200)
        db.session.delete(product)
        db.session.commit()
        response = self.client.post(
            "/admin/backup/restore",
            data={
                "_csrf": "restore-test-csrf",
                "confirm_restore": "بازیابی کامل پایگاه داده",
                "backup_file": (self.io.BytesIO(snapshot.data), "backup.json"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        restored = Product.query.filter_by(sku="RESTORE-1").first()
        self.assertIsNotNone(restored)
        self.assertEqual(restored.stock_quantity, 7)
        self.assertIn("بازیابی نسخه پشتیبان با موفقیت".encode(), response.data)


    def test_backup_restore_rejects_missing_columns_without_deleting_live_data(self):
        import json
        from app import Product
        product = Product(sku="KEEP-STRICT", slug="keep-strict", title="محصول فعلی",
                          category="women", description="", price_toman=2000,
                          stock_quantity=4, is_active=True)
        db.session.add(product)
        db.session.commit()
        snapshot_response = self.client.get("/admin/backup")
        payload = json.loads(snapshot_response.data.decode("utf-8"))
        product_table = Product.__table__.name
        payload["tables"][product_table][0].pop("title", None)
        response = self.client.post(
            "/admin/backup/restore",
            data={
                "_csrf": "restore-test-csrf",
                "confirm_restore": "بازیابی کامل پایگاه داده",
                "backup_file": (self.io.BytesIO(json.dumps(payload).encode("utf-8")), "partial.json"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(Product.query.filter_by(sku="KEEP-STRICT").first())
        self.assertIn("ستون‌های فعلی یکسان نیست".encode(), response.data)

    def test_invalid_backup_does_not_change_existing_records(self):
        from app import Product
        product = Product(sku="KEEP-1", slug="keep-one", title="باقی بماند",
                          category="women", description="", price_toman=1000,
                          stock_quantity=2, is_active=True)
        db.session.add(product)
        db.session.commit()
        response = self.client.post(
            "/admin/backup/restore",
            data={
                "_csrf": "restore-test-csrf",
                "confirm_restore": "بازیابی کامل پایگاه داده",
                "backup_file": (self.io.BytesIO(b'{"format":"wrong"}'), "wrong.json"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(Product.query.filter_by(sku="KEEP-1").first())
        self.assertIn("ساختار یا نسخه فایل پشتیبان".encode(), response.data)


class PrivateSystemDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        app.config.update(TESTING=True, SQLALCHEMY_DATABASE_URI="sqlite://",
                          SESSION_COOKIE_SECURE=False, RATELIMIT_ENABLED=False)
        self.ctx = app.app_context()
        self.ctx.push()
        db.drop_all()
        db.create_all()
        self.client = app.test_client()

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def test_system_diagnostics_are_owner_only(self):
        response = self.client.get("/admin/system")
        self.assertEqual(response.status_code, 302)
        with self.client.session_transaction() as session:
            session["owner_authenticated"] = True
        response = self.client.get("/admin/system")
        self.assertEqual(response.status_code, 200)
        self.assertIn("مرکز سلامت و آمادگی سیستم".encode(), response.data)
        self.assertIn("موتور پایگاه داده".encode(), response.data)

    def test_system_diagnostics_never_print_secret_values(self):
        import os
        previous = os.environ.get("SECRET_KEY")
        os.environ["SECRET_KEY"] = "DO_NOT_LEAK_THIS_TEST_SECRET"
        try:
            with self.client.session_transaction() as session:
                session["owner_authenticated"] = True
            response = self.client.get("/admin/system")
            self.assertEqual(response.status_code, 200)
            self.assertNotIn(b"DO_NOT_LEAK_THIS_TEST_SECRET", response.data)
        finally:
            if previous is None:
                os.environ.pop("SECRET_KEY", None)
            else:
                os.environ["SECRET_KEY"] = previous


class CatalogCsvImportTests(unittest.TestCase):
    def setUp(self):
        app.config.update(TESTING=True, SQLALCHEMY_DATABASE_URI="sqlite://",
                          SESSION_COOKIE_SECURE=False, RATELIMIT_ENABLED=False)
        self.ctx = app.app_context()
        self.ctx.push()
        db.drop_all()
        db.create_all()
        self.client = app.test_client()
        with self.client.session_transaction() as session:
            session["owner_authenticated"] = True
            session["_csrf"] = "catalog-import-csrf"

    def tearDown(self):
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def upload_csv(self, csv_text):
        import io
        return self.client.post(
            "/admin/products/import",
            data={
                "_csrf": "catalog-import-csrf",
                "products_csv": (io.BytesIO(csv_text.encode("utf-8-sig")), "catalog.csv"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )

    def test_import_accepts_persian_numbers_and_farsi_category(self):
        csv_text = (
            "title,sku,category,price_toman,compare_at_toman,stock_quantity,image_url,gallery_urls,sizes,colors,is_active,is_featured\n"
            "مانتو لینن,ELN-IMPORT-1,زنانه,۱۲۵۰۰۰۰,۱۵۰۰۰۰۰,۷,"
            "https://images.example.com/main.jpg,https://images.example.com/side.jpg|https://images.example.com/detail.jpg,"
            "\"S,M\",\"مشکی,کرم\",true,false\n"
        )
        response = self.upload_csv(csv_text)
        self.assertIn("درون‌ریزی 1 محصول".encode(), response.data)
        product = Product.query.filter_by(sku="ELN-IMPORT-1").one()
        self.assertEqual(product.price_toman, 1250000)
        self.assertEqual(product.compare_at_toman, 1500000)
        self.assertEqual(product.stock_quantity, 7)
        self.assertEqual(product.category, "women")
        self.assertEqual(product.image_url, "https://images.example.com/main.jpg")
        self.assertEqual(json.loads(product.variants_json)["sizes"], ["S", "M"])
        self.assertEqual(json.loads(product.variants_json)["colors"], ["مشکی", "کرم"])
        self.assertTrue(product.is_active)

    def test_duplicate_slug_rejects_whole_import_without_partial_changes(self):
        existing = Product(sku="OLD-001", slug="shared-slug", title="محصول قبلی",
                           category="women", description="", price_toman=50000,
                           stock_quantity=1, is_active=True)
        db.session.add(existing)
        db.session.commit()
        csv_text = (
            "title,sku,slug,category,price_toman,stock_quantity\n"
            "محصول تازه,NEW-001,shared-slug,men,100000,2\n"
        )
        response = self.upload_csv(csv_text)
        self.assertIn("قبلاً برای کالای دیگری ثبت شده".encode(), response.data)
        self.assertIsNone(Product.query.filter_by(sku="NEW-001").first())
        self.assertEqual(Product.query.count(), 1)

    def test_import_rejects_non_https_image_urls(self):
        csv_text = (
            "title,sku,category,price_toman,stock_quantity,image_url\n"
            "محصول تصویر,IMG-001,women,100000,1,http://images.example.com/item.jpg\n"
        )
        response = self.upload_csv(csv_text)
        self.assertIn("آدرس امن HTTPS".encode(), response.data)
        self.assertIsNone(Product.query.filter_by(sku="IMG-001").first())

    def test_import_requires_owner_and_csrf(self):
        with self.client.session_transaction() as session:
            session.pop("owner_authenticated", None)
            session["_csrf"] = "catalog-import-csrf"
        denied = self.client.post("/admin/products/import", data={"_csrf": "catalog-import-csrf"})
        self.assertEqual(denied.status_code, 302)
        with self.client.session_transaction() as session:
            session["owner_authenticated"] = True
        bad_csrf = self.client.post("/admin/products/import", data={"_csrf": "wrong"})
        self.assertEqual(bad_csrf.status_code, 400)

