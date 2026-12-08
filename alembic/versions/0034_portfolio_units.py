"""The portfolio as the unit. Each strategy of a portfolio takes the Master's lots times its own factor
(portfolio_items.lot_factor): one Master account trading 1 lot can make portfolios of 1, 3 or 4 lots of the same
strategy. A license copies that times the units paid for (licenses.copy_scale), sent to the Slave as the CFG factor.

Revision ID: 0034_portfolio_units
Revises: 0033_per_contract
Create Date: 2026-12-08
"""
from alembic import op
import sqlalchemy as sa

revision = "0034_portfolio_units"
down_revision = "0033_per_contract"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("licenses") as batch:
        batch.add_column(sa.Column("copy_scale", sa.Float(), nullable=False, server_default="1"))
    with op.batch_alter_table("portfolio_items") as batch:
        batch.add_column(sa.Column("lot_factor", sa.Float(), nullable=False, server_default="1"))


def downgrade():
    with op.batch_alter_table("portfolio_items") as batch:
        batch.drop_column("lot_factor")
    with op.batch_alter_table("licenses") as batch:
        batch.drop_column("copy_scale")
