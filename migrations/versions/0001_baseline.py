"""Baseline schema for ELNAZ COLLECTION.
Revision ID: 0001_baseline
Revises:
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    existing = set(inspect(bind).get_table_names())
    if "product" not in existing:
        op.create_table("product",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("sku", sa.String(80), nullable=False, unique=True),
            sa.Column("slug", sa.String(180), nullable=False, unique=True),
            sa.Column("title", sa.String(220), nullable=False),
            sa.Column("category", sa.String(30), nullable=False),
            sa.Column("description", sa.Text(), nullable=False, server_default=""),
            sa.Column("price_toman", sa.BigInteger(), nullable=False),
            sa.Column("compare_at_toman", sa.BigInteger()),
            sa.Column("image_url", sa.String(1000)),
            sa.Column("gallery_json", sa.Text(), nullable=False, server_default="[]"),
            sa.Column("variants_json", sa.Text(), nullable=False, server_default="{}"),
            sa.Column("stock_quantity", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("is_featured", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("created_at", sa.DateTime(), nullable=False))
        op.create_index("ix_product_sku", "product", ["sku"])
        op.create_index("ix_product_slug", "product", ["slug"])
        op.create_index("ix_product_title", "product", ["title"])
        op.create_index("ix_product_category", "product", ["category"])
        op.create_index("ix_product_is_active", "product", ["is_active"])
    if "order" not in existing:
        op.create_table("order",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("order_number", sa.String(32), nullable=False, unique=True),
            sa.Column("customer_name", sa.String(120), nullable=False),
            sa.Column("phone", sa.String(20), nullable=False),
            sa.Column("province", sa.String(100), nullable=False),
            sa.Column("city", sa.String(100), nullable=False),
            sa.Column("address", sa.Text(), nullable=False),
            sa.Column("postal_code", sa.String(20)),
            sa.Column("items_json", sa.Text(), nullable=False),
            sa.Column("total_toman", sa.BigInteger(), nullable=False),
            sa.Column("status", sa.String(30), nullable=False, server_default="pending"),
            sa.Column("created_at", sa.DateTime(), nullable=False))
        op.create_index("ix_order_order_number", "order", ["order_number"])
    if "audit_log" not in existing:
        op.create_table("audit_log",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("action", sa.String(80), nullable=False),
            sa.Column("entity_type", sa.String(40), nullable=False),
            sa.Column("entity_id", sa.String(80)),
            sa.Column("details", sa.String(500), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(), nullable=False))
        op.create_index("ix_audit_log_action", "audit_log", ["action"])
        op.create_index("ix_audit_log_created_at", "audit_log", ["created_at"])


def downgrade():
    # Preserve customer and order data when reverting the baseline.
    pass
