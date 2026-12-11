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
- Public product detail API and responsive detail dialog with size/color selection.
- Browser-local favorites list; no customer account or SMS dependency.
- Server-side validation of selected product variants during order requests; selected size/color are stored in the order snapshot.
- Order listing and status workflow with stock restoration on cancellation.
- Customer order tracking by order number plus matching contact phone; the public response reveals status and totals only.
- Basic robots.txt and sitemap.xml endpoints.
- No SMS provider or SMS feature is included.

## Local setup
```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export SECRET_KEY="use-a-long-random-secret"
export ADMIN_USERNAME="your-owner-login"
export ADMIN_PASSWORD="use-a-unique-strong-password"
python app.py
```
Open http://localhost:5000. Admin: http://localhost:5000/admin/login.

## Render deployment
1. Create a Blueprint from this repository.
2. Ensure PostgreSQL is provisioned and `DATABASE_URL` is connected.
3. Set `SECRET_KEY`, `ADMIN_USERNAME`, and `ADMIN_PASSWORD` as private environment variables.
4. Build command: `pip install -r requirements.txt`
5. Start command: `flask --app app db upgrade && gunicorn app:app`
6. Confirm the service health endpoint: `/health`.

## Important launch requirements
- Set a strong, unique admin password before deployment. Never commit secrets.
- Use a managed database with backups before accepting real orders.
- Payment is intentionally not enabled; choose and verify an Iranian payment provider later.
- SMS is intentionally excluded.
- Real product data, photographs, shipping terms, return policy, and customer support details must be supplied by the store owner.
- Enamad, Torob, domain, shipping provider, and gift-service connections require the owner's verified accounts and approvals.
- The current product editor accepts image URLs; secure image upload/storage and multiple product image management remain to be implemented.
- The current order form is an order request flow, not a paid checkout.
- Regression tests cover product details, variant validation, stock reservation, and private order tracking; GitHub Actions runs them on pushes and pull requests.
- Before public launch, configure persistent rate-limit storage, managed database backups, stronger deployment monitoring, privacy/terms pages, and a security review.
- Database migrations are versioned in `migrations/`; create future revisions with `flask --app app db migrate -m "describe change"` and apply with `flask --app app db upgrade`.
- No fake inventory is seeded. Add only real, approved products.
