"""Per-contract billing: a plan can be a price per contract, the client buys a quantity of it, and a reduction of the
quantity waits for the renewal.

Revision ID: 0033_per_contract
Revises: 0032_hosting_item
Create Date: 2026-12-08
"""
from alembic import op
import sqlalchemy as sa

revision = "0033_per_contract"
down_revision = "0032_hosting_item"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("listing_plans") as batch:
        batch.add_column(sa.Column("per_contract", sa.Boolean(), nullable=False, server_default=sa.false()))
    with op.batch_alter_table("subscriptions") as batch:
        batch.add_column(sa.Column("quantity", sa.Integer(), nullable=False, server_default="1"))
        batch.add_column(sa.Column("pending_quantity", sa.Integer(), nullable=True))


def downgrade():
    with op.batch_alter_table("subscriptions") as batch:
        batch.drop_column("pending_quantity")
        batch.drop_column("quantity")
    with op.batch_alter_table("listing_plans") as batch:
        batch.drop_column("per_contract")
