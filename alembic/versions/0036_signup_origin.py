"""Where each client came from: the campaign of the link that brought it to the sign-up (funnel.clean_origin).

Revision ID: 0036_signup_origin
Revises: 0035_funnel
Create Date: 2026-12-09
"""
from alembic import op
import sqlalchemy as sa

revision = "0036_signup_origin"
down_revision = "0035_funnel"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("signup_origin", sa.Text(), nullable=True))


def downgrade():
    with op.batch_alter_table("users") as batch:
        batch.drop_column("signup_origin")
