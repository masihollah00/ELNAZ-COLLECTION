"""Add verified product reviews.
Revision ID: 0007_product_reviews
Revises: 0006_customer_support
"""
from alembic import op
import sqlalchemy as sa

revision = "0007_product_reviews"
down_revision = "0006_customer_support"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "product_review",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("product_id", sa.Integer(), sa.ForeignKey("product.id"), nullable=False),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("order.id"), nullable=False),
        sa.Column("customer_name", sa.String(120), nullable=False),
        sa.Column("rating", sa.Integer(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_product_review_product_id", "product_review", ["product_id"])
    op.create_index("ix_product_review_order_id", "product_review", ["order_id"])
    op.create_index("ix_product_review_status", "product_review", ["status"])


def downgrade():
    op.drop_index("ix_product_review_status", table_name="product_review")
    op.drop_index("ix_product_review_order_id", table_name="product_review")
    op.drop_index("ix_product_review_product_id", table_name="product_review")
    op.drop_table("product_review")
