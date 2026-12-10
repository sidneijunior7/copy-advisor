"""Per-manager Stripe API key and webhook credentials so each trader collects portfolio subscriptions on their own
Stripe account, separate from the platform's account.

Revision ID: 0038_manager_stripe
Revises: 0037_official_faq
Create Date: 2026-12-10
"""
from alembic import op
import sqlalchemy as sa

revision = "0038_manager_stripe"
down_revision = "0037_official_faq"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("stripe_secret_key_enc", sa.Text(), nullable=True))
    op.add_column("users", sa.Column("stripe_webhook_secret_enc", sa.Text(), nullable=True))
    op.add_column("users", sa.Column("stripe_webhook_token", sa.String(length=64), nullable=True))
    op.add_column("users", sa.Column("stripe_key_hint", sa.String(length=32), nullable=True))
    op.add_column("users", sa.Column("stripe_webhook_hint", sa.String(length=32), nullable=True))
    op.add_column("users", sa.Column("stripe_updated_at", sa.DateTime(), nullable=True))
    op.create_index("ix_users_stripe_webhook_token", "users", ["stripe_webhook_token"], unique=True)

    op.add_column("subscriptions", sa.Column("stripe_customer_id", sa.String(length=64), nullable=True))
    op.add_column("subscriptions", sa.Column("stripe_owner_user_id", sa.Integer(), nullable=True))


def downgrade():
    op.drop_column("subscriptions", "stripe_owner_user_id")
    op.drop_column("subscriptions", "stripe_customer_id")

    op.drop_index("ix_users_stripe_webhook_token", table_name="users")
    op.drop_column("users", "stripe_updated_at")
    op.drop_column("users", "stripe_webhook_hint")
    op.drop_column("users", "stripe_key_hint")
    op.drop_column("users", "stripe_webhook_token")
    op.drop_column("users", "stripe_webhook_secret_enc")
    op.drop_column("users", "stripe_secret_key_enc")
