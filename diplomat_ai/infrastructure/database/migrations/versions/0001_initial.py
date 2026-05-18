"""Initial schema: users, dialogs, messages

Revision ID: 0001
Revises:
Create Date: 2026-01-01 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE TYPE user_role AS ENUM ('sales_manager', 'entrepreneur', 'freelancer', 'hr', 'other')")
    op.execute("CREATE TYPE dialog_status AS ENUM ('in_progress', 'completed', 'abandoned')")
    op.execute("CREATE TYPE message_role AS ENUM ('user', 'assistant', 'system')")

    op.create_table(
        "users",
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("username", sa.String(255), nullable=True),
        sa.Column("full_name", sa.String(512), nullable=False),
        sa.Column(
            "role",
            postgresql.ENUM(
                "sales_manager", "entrepreneur", "freelancer", "hr", "other",
                name="user_role",
                create_type=False,
            ),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("dialogs_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("average_score", sa.Float(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "dialogs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column("scenario_id", sa.String(128), nullable=False),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "status",
            postgresql.ENUM(
                "in_progress", "completed", "abandoned",
                name="dialog_status",
                create_type=False,
            ),
            nullable=False,
        ),
        sa.Column("messages_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("feedback_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_table(
        "messages",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dialog_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "role",
            postgresql.ENUM(
                "user", "assistant", "system",
                name="message_role",
                create_type=False,
            ),
            nullable=False,
        ),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("turn_number", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["dialog_id"], ["dialogs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )

    op.create_index("ix_dialogs_user_id", "dialogs", ["user_id"])
    op.create_index("ix_dialogs_status", "dialogs", ["status"])
    op.create_index("ix_messages_dialog_id", "messages", ["dialog_id"])


def downgrade() -> None:
    op.drop_index("ix_messages_dialog_id", table_name="messages")
    op.drop_index("ix_dialogs_status", table_name="dialogs")
    op.drop_index("ix_dialogs_user_id", table_name="dialogs")
    op.drop_table("messages")
    op.drop_table("dialogs")
    op.drop_table("users")
    op.execute("DROP TYPE message_role")
    op.execute("DROP TYPE dialog_status")
    op.execute("DROP TYPE user_role")
