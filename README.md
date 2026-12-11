# ELNAZ COLLECTION

Premium Persian RTL fashion-commerce platform for women's, men's and children's clothing.

## Current foundation
- Responsive Persian storefront with premium editorial visual direction.
- Product catalogue API with category, search, sorting and pagination.
- Persistent shopping cart in the customer's browser.
- Order-request API with server-side product and price validation.
- PostgreSQL support through DATABASE_URL; SQLite is used for local development.
- Render blueprint and health endpoint.

## Run locally
```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```
Open http://localhost:5000.

## Deploy on Render
1. Create a Blueprint from this repository, or create a Python web service.
2. Build command: `pip install -r requirements.txt`
3. Start command: `gunicorn app:app`
4. Configure PostgreSQL and set `DATABASE_URL`.
5. Set a strong `SECRET_KEY`.

## Launch gates
- No sample or fake inventory is seeded; only approved products should be published.
- Payment is intentionally disabled pending selection and testing of an Iranian provider.
- Owner-only admin authentication and catalogue/order management are required before public launch.
- Enamad, Torob, SMS, shipping, custom domain and gift-service integrations require verified accounts and approvals.
- Never store card details or payment credentials in this application.
