"""Batch screenshots: images a Customer attaches to a delivered batch.

The file lives under the batch directory; the row records who attached it and
how to serve it. The 0055 baseline builds fresh schemas from the current
models, so every step here is guarded.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op


revision = "20261207_0058"
down_revision = "20261119_0057"
branch_labels = None
depends_on = None

TABLE = "batch_screenshots"
INDEX = "ix_batch_screenshots_request_id"


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table(TABLE):
        op.create_table(
            TABLE,
            sa.Column("id", sa.Uuid(), primary_key=True),
            sa.Column(
                "request_id",
                sa.Uuid(),
                sa.ForeignKey("lead_requests.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("uploaded_by", sa.String(length=160), nullable=False),
            sa.Column("filename", sa.String(length=255), nullable=False),
            sa.Column("content_type", sa.String(length=32), nullable=False),
            sa.Column("byte_count", sa.Integer(), nullable=False),
            sa.Column("storage_path", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
    indexes = {row["name"] for row in sa.inspect(op.get_bind()).get_indexes(TABLE)}
    if INDEX not in indexes:
        op.create_index(INDEX, TABLE, ["request_id"])


def downgrade() -> None:
    if sa.inspect(op.get_bind()).has_table(TABLE):
        op.drop_table(TABLE)
