"""Add AI pipeline columns.

Revision ID: 0002
Revises: 0001
Create Date: 2026-03-02
"""

from typing import Sequence, Union
import sqlalchemy as sa
from sqlalchemy.dialects import mysql
from alembic import op

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # conversations: world model persistence
    op.add_column("conversations", sa.Column("world_model", mysql.JSON, nullable=True))
    op.add_column("conversations", sa.Column("session_signals", mysql.JSON, nullable=True))

    # attachments: file hash for analysis cache lookup
    op.add_column("attachments", sa.Column("file_hash", sa.String(64), nullable=True))
    op.create_index("idx_attachments_file_hash", "attachments", ["file_hash"])

    # file_blobs: MySQL blob storage
    # NOTE: This table is created unconditionally regardless of STORAGE_TYPE.
    # Migrations must not contain runtime conditionals — an unused table is harmless.
    op.create_table(
        "file_blobs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("file_hash", sa.String(64), unique=True, nullable=False),
        sa.Column("content_type", sa.String(100), nullable=False),
        sa.Column("data", sa.LargeBinary, nullable=False),
        sa.Column("created_at", sa.DateTime, server_default=sa.func.now()),
    )
    op.create_index("idx_file_blobs_hash", "file_blobs", ["file_hash"])


def downgrade() -> None:
    op.drop_index("idx_file_blobs_hash", "file_blobs")
    op.drop_table("file_blobs")
    op.drop_index("idx_attachments_file_hash", "attachments")
    op.drop_column("attachments", "file_hash")
    op.drop_column("conversations", "session_signals")
    op.drop_column("conversations", "world_model")
