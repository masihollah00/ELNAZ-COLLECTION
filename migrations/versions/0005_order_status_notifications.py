"""Create customer-visible order notification history.
Revision ID: 0005_order_status_notifications
Revises: 0004_order_shipment_tracking
"""
from alembic import op
import sqlalchemy as sa

revision = "0005_order_status_notifications"
down_revision = "0004_order_shipment_tracking"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "order_status_event",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("order.id"), nullable=False),
        sa.Column("event_type", sa.String(length=40), nullable=False, server_default="status"),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("message", sa.String(length=500), nullable=False, server_default=""),
        sa.Column("customer_visible", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_order_status_event_order_id", "order_status_event", ["order_id"])
    op.create_index("ix_order_status_event_customer_visible", "order_status_event", ["customer_visible"])
    op.create_index("ix_order_status_event_created_at", "order_status_event", ["created_at"])


def downgrade():
    op.drop_index("ix_order_status_event_created_at", table_name="order_status_event")
    op.drop_index("ix_order_status_event_customer_visible", table_name="order_status_event")
    op.drop_index("ix_order_status_event_order_id", table_name="order_status_event")
    op.drop_table("order_status_event")
