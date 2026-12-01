"""Hosting paid with the portfolio: the hosting can be an item of the portfolio's Stripe subscription, chosen in the
checkout, instead of a subscription of its own.

Revision ID: 0032_hosting_item
Revises: 0031_credential
Create Date: 2026-12-01
"""
from alembic import op
import sqlalchemy as sa

revision = "0032_hosting_item"
down_revision = "0031_credential"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("hosted_terminals") as batch:
        batch.add_column(sa.Column("stripe_item_id", sa.String(64), nullable=True))


def downgrade():
    with op.batch_alter_table("hosted_terminals") as batch:
        batch.drop_column("stripe_item_id")
