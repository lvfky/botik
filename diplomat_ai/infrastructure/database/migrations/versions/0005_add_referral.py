"""add referral columns to users

Revision ID: 0005
Revises: 0004
Create Date: 2026-05-07

"""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("referred_by", sa.BigInteger(), nullable=True))
    op.add_column(
        "users",
        sa.Column("referral_count", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    op.drop_column("users", "referral_count")
    op.drop_column("users", "referred_by")
