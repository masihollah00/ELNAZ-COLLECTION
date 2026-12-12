"""Customer return and exchange requests.
Revision ID: 0003_return_requests
Revises: 0002_coupons_loyalty
"""
from alembic import op
import sqlalchemy as sa

revision = "0003_return_requests"
down_revision = "0002_coupons_loyalty"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "return_request",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("order.id"), nullable=False),
        sa.Column("order_number", sa.String(32), nullable=False),
        sa.Column("phone", sa.String(20), nullable=False),
        sa.Column("customer_name", sa.String(120), nullable=False, server_default=""),
        sa.Column("request_type", sa.String(12), nullable=False),
        sa.Column("reason", sa.String(60), nullable=False),
        sa.Column("item_details", sa.String(1000), nullable=False, server_default=""),
        sa.Column("customer_note", sa.Text(), nullable=False, server_default=""),
        sa.Column("status", sa.String(20), nullable=False, server_default="received"),
        sa.Column("admin_note", sa.String(1000), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_return_request_order_id", "return_request", ["order_id"])
    op.create_index("ix_return_request_order_number", "return_request", ["order_number"])
    op.create_index("ix_return_request_phone", "return_request", ["phone"])
    op.create_index("ix_return_request_status", "return_request", ["status"])


def downgrade():
    op.drop_index("ix_return_request_status", table_name="return_request")
    op.drop_index("ix_return_request_phone", table_name="return_request")
    op.drop_index("ix_return_request_order_number", table_name="return_request")
    op.drop_index("ix_return_request_order_id", table_name="return_request")
    op.drop_table("return_request")
