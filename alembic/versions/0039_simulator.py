"""The Ambiente de Testes (Conta Simulação): a client follows a portfolio's real trades with fictional money for a month,
and earns badges for how it behaves, never for the profit.

Revision ID: 0039_simulator
Revises: 0038_manager_stripe
Create Date: 2026-12-15
"""
from alembic import op
import sqlalchemy as sa

revision = "0039_simulator"
down_revision = "0038_manager_stripe"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "simulations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("listing_id", sa.Integer(), sa.ForeignKey("listings.id"), nullable=False),
        sa.Column("portfolio_id", sa.Integer(), sa.ForeignKey("portfolios.id"), nullable=False),
        sa.Column("capital", sa.Float(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("dd_guess_pct", sa.Float(), nullable=True),
        sa.Column("dd_real_pct", sa.Float(), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("ends_at", sa.DateTime(), nullable=False),
        sa.Column("replay_done_at", sa.DateTime(), nullable=True),
        sa.Column("streak", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("best_streak", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_visit_day", sa.Date(), nullable=True),
        sa.Column("details_seen", sa.Text(), nullable=True),
        sa.Column("converted_subscription_id", sa.Integer(), sa.ForeignKey("subscriptions.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("user_id", "listing_id", name="uq_simulations_user_listing"),
    )
    op.create_index("ix_simulations_user_id", "simulations", ["user_id"])
    op.create_index("ix_simulations_listing_id", "simulations", ["listing_id"])
    op.create_index("ix_simulations_portfolio_id", "simulations", ["portfolio_id"])
    op.create_table(
        "simulation_badges",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("simulation_id", sa.Integer(), sa.ForeignKey("simulations.id"), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("earned_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("simulation_id", "code", name="uq_simulation_badges_code"),
    )
    op.create_index("ix_simulation_badges_simulation_id", "simulation_badges", ["simulation_id"])


def downgrade():
    op.drop_index("ix_simulation_badges_simulation_id", table_name="simulation_badges")
    op.drop_table("simulation_badges")
    op.drop_index("ix_simulations_portfolio_id", table_name="simulations")
    op.drop_index("ix_simulations_listing_id", table_name="simulations")
    op.drop_index("ix_simulations_user_id", table_name="simulations")
    op.drop_table("simulations")
