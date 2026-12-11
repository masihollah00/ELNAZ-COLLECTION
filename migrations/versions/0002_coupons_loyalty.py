"""Coupons, loyalty and order totals.
Revision ID: 0002_coupons_loyalty
Revises: 0001_baseline
"""
from alembic import op
import sqlalchemy as sa

revision = "0002_coupons_loyalty"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("order") as batch:
        batch.add_column(sa.Column("coupon_code", sa.String(40), nullable=True))
        batch.add_column(sa.Column("subtotal_toman", sa.BigInteger(), nullable=False, server_default="0"))
        batch.add_column(sa.Column("discount_toman", sa.BigInteger(), nullable=False, server_default="0"))
        batch.add_column(sa.Column("shipping_toman", sa.BigInteger(), nullable=False, server_default="0"))
        batch.add_column(sa.Column("points_awarded", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table(
        "coupon",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(40), nullable=False, unique=True),
        sa.Column("discount_type", sa.String(10), nullable=False, server_default="percent"),
        sa.Column("discount_value", sa.BigInteger(), nullable=False),
        sa.Column("minimum_subtotal_toman", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("maximum_discount_toman", sa.BigInteger()),
        sa.Column("max_uses", sa.Integer()),
        sa.Column("per_phone_limit", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("used_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("starts_at", sa.DateTime()),
        sa.Column("expires_at", sa.DateTime()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_coupon_code", "coupon", ["code"])
    op.create_table(
        "loyalty_account",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("phone", sa.String(20), nullable=False, unique=True),
        sa.Column("customer_name", sa.String(120), nullable=False, server_default=""),
        sa.Column("points", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("lifetime_points", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_loyalty_account_phone", "loyalty_account", ["phone"])


def downgrade():
    op.drop_index("ix_loyalty_account_phone", table_name="loyalty_account")
    op.drop_table("loyalty_account")
    op.drop_index("ix_coupon_code", table_name="coupon")
    op.drop_table("coupon")
    with op.batch_alter_table("order") as batch:
        batch.drop_column("points_awarded")
        batch.drop_column("shipping_toman")
        batch.drop_column("discount_toman")
        batch.drop_column("subtotal_toman")
        batch.drop_column("coupon_code")
