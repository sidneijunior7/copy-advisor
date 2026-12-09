"""The sales funnel (funnel.py): the WhatsApp a client may give at sign-up with its consent, and the stop of the
funnel's emails.

Revision ID: 0035_funnel
Revises: 0034_portfolio_units
Create Date: 2026-12-09
"""
from alembic import op
import sqlalchemy as sa

revision = "0035_funnel"
down_revision = "0034_portfolio_units"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("phone", sa.String(16), nullable=True))
        batch.add_column(sa.Column("whatsapp_opt_in_at", sa.DateTime(), nullable=True))
        batch.add_column(sa.Column("funnel_stopped_at", sa.DateTime(), nullable=True))


def downgrade():
    with op.batch_alter_table("users") as batch:
        batch.drop_column("funnel_stopped_at")
        batch.drop_column("whatsapp_opt_in_at")
        batch.drop_column("phone")
