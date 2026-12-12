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

## Premium experience pack 02 — 50 refinements
A second focused polish pass is shared across storefront, product, customer, support, returns, information, size-guide and admin shells. It includes:
1. Consistent scroll offsets; 2. improved text rendering; 3. responsive image bounds; 4. touch-safe buttons; 5. consistent control transitions; 6. clean primary-link decoration; 7. refined header backdrop; 8. protected wordmark wrapping; 9. larger navigation hit areas; 10. rounded header controls; 11. visible keyboard focus; 12. readable announcement spacing; 13. balanced hero width; 14. improved hero copy measure; 15. aligned hero note; 16. refined hero framing; 17. layered hero stamp; 18. aligned trust strip; 19. icon/text trust alignment; 20. category heading rhythm; 21. isolated category cards; 22. balanced category titles; 23. clearer category calls to action; 24. controlled editorial heading width; 25. improved style-card line height; 26. catalog anchor offset; 27. translucent toolbar; 28. contained category scrolling; 29. larger category tabs; 30. flexible search field; 31. aligned catalog filters; 32. robust filter-summary wrapping; 33. optimized product-grid containment; 34. consistent product-card layout; 35. isolated product imagery; 36. full-width product image control; 37. consistent image cropping; 38. larger quick-action targets; 39. flexible product information; 40. clamped product titles; 41. balanced product action layout; 42. tabular price numerals; 43. larger add-to-cart target; 44. centered empty states; 45. contained cart scrolling; 46. aligned cart rows; 47. larger quantity controls; 48. checkout anchor spacing; 49. safe product-detail wrapping; 50. improved footer rhythm.
Additional storefront reliability changes sanitize restored cart/favorite/compare state, ignore stale catalog and product-detail responses, synchronize saved state across tabs, and keep the mobile-menu accessibility state accurate. These are UI and client-side reliability improvements; they do not enable SMS, wallet, or payment processing.

## Homepage luxury art direction — 50-point pass
The homepage has been rebuilt around a high-end editorial fashion direction rather than a generic storefront landing page. The first screen now uses a large Persian brand statement, a framed campaign stage, stronger hierarchy, a clear primary/secondary action, and a compact brand signature. When published catalog items have images, the hero automatically features up to three real products with live catalog titles and prices; selecting one opens the existing product detail dialog. If there are no product photos yet, a designed abstract fallback remains visible rather than inventing product photography.
The page also replaces generic decorative editorial tiles with a brand manifesto, removes the disabled “coming soon” service-card block from the homepage, elevates category tiles and catalog presentation, and tightens responsive layouts for mobile and tablet. A dedicated stylesheet contains 50 documented art-direction and layout refinements. No payment, SMS, wallet, or external fulfillment capability is represented as active.

## Operational handover and database backups
- The admin settings page provides an owner-authenticated, rate-limited on-demand JSON database export at `/admin/backup`. The export includes all application tables and row counts, is delivered as an attachment, is marked no-store, and is recorded in the audit log.
- Treat backup files as confidential: they contain customer contact, address, order, support and loyalty data. Store them encrypted with access limited to authorized operators.
- The application export is a manual recovery artifact, not an automated backup schedule and not a restore mechanism. Configure provider-managed automated backups / point-in-time recovery for the production database and periodically rehearse a restore into a separate staging database before relying on it.
- Keep `SECRET_KEY` stable and private, use a persistent production database, configure a persistent rate-limit store (for example a managed Redis-compatible service), and verify HTTPS, custom domain, Uploadcare CDN, and actual image uploads in the deployed environment.
- Payment gateway, SMS, wallet, shipping-provider automation, marketplace feed and trust badges are intentionally not represented as active. Activate only after credentials, legal/business approvals, and end-to-end tests are available.
- CI verifies Python compilation, database migrations, and the regression suite. A green CI run does not by itself verify Render deployment, production database backups, third-party uploads, payment settlement, or live shipping.


## Flagship visual and security notice update
- Added a dedicated fuchsia/black homepage theme aligned with the supplied ELNAZ reference direction.
- Fixed a duplicated shop-section opening tag in the homepage template.
- Expanded the owner audit page with an explicit anti-sabotage and suspicious-activity notice. The notice distinguishes logged events from confirmed attacks.
- Added regression coverage for homepage theme delivery, template structure, and the public security information page.


## Finalization audit (2026-12-12)
The repository includes the following implemented application areas, backed by Flask routes, templates, database models, and regression tests:
- Persian RTL storefront, category browsing, search, sorting, product detail, variant validation, stock-aware cart and checkout.
- Customer center, verified customer profile and addresses, order tracking and status notifications.
- Coupons, loyalty points, support tickets and replies, verified-purchase reviews and moderation, returns/exchanges.
- Owner-only administration for products, CSV import/export, bulk catalog operations, orders, shipment tracking, customers, promotions, analytics, settings, audit logs, and manual JSON backup.
- Security controls including CSRF protection on protected forms, rate limiting on sensitive endpoints, secure session settings, response security headers, audit events, and a suspicious-login warning threshold.
- Sitemap, robots rules, canonical/social metadata, and structured product metadata.
- A unified fuchsia/black visual layer is now linked to the homepage, product detail, customer center, support, returns, size guide, information pages, owner console, and owner login.

### Explicit exclusions and items requiring external setup or real business data
- SMS notifications are intentionally excluded.
- Wallet functionality is intentionally excluded.
- Payment gateway activation is postponed until the final launch stage.
- The exact supplied Elnaz Collection logo artwork is installed as `static/images/elnaz-original-logo.webp` and used across storefront headers/footers. The supplied campaign hero asset is installed as `static/images/elnaz-hero-campaign.webp`.
- A 2,000-item catalog requires genuine product records, descriptions, variants, stock and licensed product photography. The import template is available; fabricated catalog entries are not shipped.
- Custom domain, payment provider credentials, shipping-provider account/API, CDN configuration, and any marketplace/trust-mark integrations require the store owner's external accounts and verification.
- Render production deployment and real transaction/backup-restore drills must be verified on the live service; a passing GitHub test run does not prove production readiness.
- Infrastructure-level WAF, DDoS mitigation, distributed rate limiting, and automated off-site backup depend on host/provider configuration and are not represented as enabled by application code alone.

### Release gate
Do not label the store production-ready until the current GitHub Actions run passes, the latest commit is deployed to Render, and an owner-approved live checklist covers product image upload, variant purchase, stock reservation/release, coupon application, customer tracking, support, returns, backup download/restore, mobile layout, and access-control checks.

- Owner-only audit CSV export with selectable 7/30/90-day or all-history range, no-store response headers, bounded rows, and spreadsheet-formula neutralization.

- Owner-only full JSON backup restore page with explicit confirmation, schema/table/row validation, transaction rollback on failure, and PostgreSQL sequence synchronization.

- Private owner-only operational diagnostics page reports database probe, session configuration, admin credentials presence, Uploadcare key presence, persistent rate-limit storage, and manual backup capabilities without exposing secret values.

- Backup restoration validates every table and every row against the exact current column set; row replacement and PostgreSQL sequence synchronization run in one transaction so a failure rolls back the complete restore.

- Bulk catalog CSV import supports up to 2,000 real products, Persian/English numeric input and Persian/English category labels, secure HTTPS image URLs, gallery URLs, sizes, colors, SKU-based updates, duplicate slug checks, and owner/CSRF/rate-limit protections. The repository includes a blank CSV header template; no sample inventory, images, prices, or stock are fabricated.
