# ELNAZ COLLECTION

Premium Persian RTL fashion-commerce platform for women's, men's and children's clothing.

## Implemented foundation
- Responsive Persian storefront and product catalogue.
- Category browsing, search, sorting and pagination.
- Server-side product pricing and stock validation.
- Browser-persisted cart and order-request submission.
- PostgreSQL support; SQLite for local development.
- Private owner login, session protection and CSRF validation for admin forms.
- Owner dashboard with catalogue, stock and order metrics.
- Owner-only audit trail for logins, product changes, order creation and order status changes.
- Rate limits on public product and order APIs and admin login.
- Versioned database schema with Flask-Migrate/Alembic; Render runs migrations before the web process.
- Product creation, editing, publishing, SKU, price, sale price, stock, sizes and colors.
- Secure multi-image product gallery uploads through Uploadcare, with image type, dimension and size checks.
- Bulk CSV import/upsert for up to 2,000 real products, full CSV export and paginated owner catalogue.
- SEO-friendly individual product pages with canonical/Open Graph metadata and Product structured data.
- Persistent browser-side product comparison (up to four items) and favorites.
- Public product detail API and responsive detail dialog with size/color selection.
- Browser-local favorites list; no customer account or SMS dependency.
- Server-side validation of selected product variants during order requests; selected size/color are stored in the order snapshot.
- Searchable, paginated owner order management with CSV export.
- Order status transitions are constrained to valid workflow steps; cancellation restores reserved stock once.
- Product archiving preserves order history.
- Customer order tracking by order number plus matching contact phone; the public response reveals status and totals only.
- Dynamic sitemap containing active product pages and store information pages; robots.txt excludes the owner area.
- Store information pages for delivery, returns, privacy, terms and brand story.
- Database readiness probe at `/health`.
- No SMS provider or SMS feature is included.
- Owner-managed coupon codes support fixed or percentage discounts, minimum basket values, total-use limits, and per-phone limits.
- Customer club points are credited once when an order is marked delivered; customers can see their balance after verifying an order number and matching phone.
- Flat shipping cost and free-shipping threshold are configurable through `SHIPPING_FLAT_TOMAN` and `FREE_SHIPPING_THRESHOLD_TOMAN`. Carrier API automation is not enabled until a provider and its official API are selected.

## Local setup
```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export SECRET_KEY="use-a-long-random-secret"
export ADMIN_USERNAME="your-owner-login"
export ADMIN_PASSWORD="use-a-unique-strong-password"
export COOKIE_SECURE=false  # only for local HTTP development
python app.py
```
Open http://localhost:5000. Admin: http://localhost:5000/admin/login.

## Render deployment
1. Create a Blueprint from this repository.
2. Ensure PostgreSQL is provisioned and `DATABASE_URL` is connected.
3. Set `SECRET_KEY`, `ADMIN_USERNAME`, and `ADMIN_PASSWORD` as private environment variables.
4. For product image uploads, create an Uploadcare project and set `UPLOADCARE_PUBLIC_KEY` in Render. The public key is used server-side for direct uploads; do not expose secret keys in browser code. These are server-side secrets; never put them in browser code.
5. For production rate limiting across restarts/instances, set `RATELIMIT_STORAGE_URI` to a managed Redis-compatible storage URL.
6. Shipping rules can be set with `SHIPPING_FLAT_TOMAN` and `FREE_SHIPPING_THRESHOLD_TOMAN` (toman). Leave both at 0 until real delivery prices are approved.
7. Payment, shipping API, and Enamad variables are placeholders for secure configuration only; the integrations are not considered active until their provider-specific implementation and approval are complete.
8. Build command: `pip install -r requirements.txt`
9. Start command: `flask --app app db upgrade && gunicorn app:app`
10. Confirm the service health endpoint: `/health`; it checks database connectivity.

## Important launch requirements
- Set a strong, unique admin password before deployment. Never commit secrets.
- Use a managed database with backups before accepting real orders.
- Payment is intentionally not enabled; choose and verify an Iranian payment provider later.
- SMS is intentionally excluded.
- Real product data, photographs, shipping terms, return policy, and customer support details must be supplied by the store owner.
- Enamad, Torob feed onboarding, domain, shipping provider, payment gateway and gift-service connections require the owner's verified accounts, exact provider specifications and approvals. No unverified integration is represented as active.
- Uploadcare image uploads require `UPLOADCARE_PUBLIC_KEY`; uploaded files are stored permanently and delivered through the Uploadcare CDN. URL-based gallery images must use HTTPS.
- The current order form is an order request flow, not a paid checkout.
- Regression tests cover product details, variant validation, stock reservation, and private order tracking; A GitHub Actions workflow is configured to compile the Python files and run them on pushes and pull requests.
- Before public launch, configure persistent rate-limit storage, managed database backups, deployment monitoring, owner-approved delivery/returns wording, a security review, and verified product content.
- Database migrations are versioned in `migrations/`; create future revisions with `flask --app app db migrate -m "describe change"` and apply with `flask --app app db upgrade`.
- No fake inventory is seeded. Add only real, approved products.

## Experience refinement pack
The shared `static/css/experience-refinement.css` layer provides a 20-point storefront and owner-console polish pass:
1. Consistent keyboard focus indicators.
2. Clear text selection styling.
3. Safer touch interaction feedback.
4. Device safe-area spacing for sticky headers and footers.
5. More balanced responsive hero typography.
6. Refined hero artwork framing.
7. Interactive category-card feedback.
8. Responsive category-grid sizing.
9. Better trust-strip wrapping.
10. Subtle editorial-card hover feedback.
11. Anchor offsets for sticky catalog controls.
12. Larger, touch-friendly catalog filter fields.
13. More readable active-filter summaries.
14. Gentle product-image hover treatment.
15. Safe-area and contained scrolling for the cart drawer.
16. Viewport-constrained dialogs on mobile.
17. Improved product-gallery and purchase-panel behavior.
18. More resilient customer dashboard cards and order timelines.
19. Scroll-contained support conversations and readable request forms.
20. Responsive return steps, admin tables, reduced-motion support and print layouts.

The stylesheet is shared by the home, product, customer, support, returns, information, size-guide and admin shells. It does not activate SMS, payment processing, or external shipping integrations.
