"""Add shipment tracking metadata to orders.
Revision ID: 0004_order_shipment_tracking
Revises: 0003_return_requests
"""
from alembic import op
import sqlalchemy as sa

revision = "0004_order_shipment_tracking"
down_revision = "0003_return_requests"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("order") as batch:
        batch.add_column(sa.Column("shipping_provider", sa.String(80), nullable=False, server_default=""))
        batch.add_column(sa.Column("tracking_code", sa.String(100), nullable=False, server_default=""))
        batch.add_column(sa.Column("tracking_url", sa.String(500), nullable=False, server_default=""))
        batch.add_column(sa.Column("shipped_at", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("delivery_note", sa.String(500), nullable=False, server_default=""))


def downgrade():
    with op.batch_alter_table("order") as batch:
        batch.drop_column("delivery_note")
        batch.drop_column("shipped_at")
        batch.drop_column("tracking_url")
        batch.drop_column("tracking_code")
        batch.drop_column("shipping_provider")
