"""Add verified customer saved addresses.
Revision ID: 0008_customer_addresses
Revises: 0007_product_reviews
"""
from alembic import op
import sqlalchemy as sa

revision = "0008_customer_addresses"
down_revision = "0007_product_reviews"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "customer_address",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("phone", sa.String(20), nullable=False),
        sa.Column("label", sa.String(60), nullable=False, server_default="نشانی"),
        sa.Column("province", sa.String(100), nullable=False),
        sa.Column("city", sa.String(100), nullable=False),
        sa.Column("address", sa.Text(), nullable=False),
        sa.Column("postal_code", sa.String(20), nullable=False, server_default=""),
        sa.Column("is_default", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_customer_address_phone", "customer_address", ["phone"])
    op.create_index("ix_customer_address_is_default", "customer_address", ["is_default"])


def downgrade():
    op.drop_index("ix_customer_address_is_default", table_name="customer_address")
    op.drop_index("ix_customer_address_phone", table_name="customer_address")
    op.drop_table("customer_address")
