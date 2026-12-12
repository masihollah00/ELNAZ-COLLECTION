"""Create customer support tickets and message threads.
Revision ID: 0006_customer_support
Revises: 0005_order_status_notifications
"""
from alembic import op
import sqlalchemy as sa

revision = "0006_customer_support"
down_revision = "0005_order_status_notifications"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "support_ticket",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("ticket_number", sa.String(24), nullable=False, unique=True),
        sa.Column("customer_name", sa.String(120), nullable=False),
        sa.Column("phone", sa.String(20), nullable=False),
        sa.Column("subject", sa.String(160), nullable=False),
        sa.Column("category", sa.String(30), nullable=False, server_default="general"),
        sa.Column("status", sa.String(20), nullable=False, server_default="open"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_support_ticket_ticket_number", "support_ticket", ["ticket_number"])
    op.create_index("ix_support_ticket_phone", "support_ticket", ["phone"])
    op.create_index("ix_support_ticket_status", "support_ticket", ["status"])
    op.create_table(
        "support_message",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("ticket_id", sa.Integer(), sa.ForeignKey("support_ticket.id"), nullable=False),
        sa.Column("sender", sa.String(12), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_support_message_ticket_id", "support_message", ["ticket_id"])


def downgrade():
    op.drop_index("ix_support_message_ticket_id", table_name="support_message")
    op.drop_table("support_message")
    op.drop_index("ix_support_ticket_status", table_name="support_ticket")
    op.drop_index("ix_support_ticket_phone", table_name="support_ticket")
    op.drop_index("ix_support_ticket_ticket_number", table_name="support_ticket")
    op.drop_table("support_ticket")
