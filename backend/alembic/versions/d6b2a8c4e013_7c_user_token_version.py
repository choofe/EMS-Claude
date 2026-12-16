"""7c: per-user access-token version

Revision ID: d6b2a8c4e013
Revises: c5a1f7d3e902
Create Date: 2026-12-16

users.token_version (integer, NOT NULL, default 0). It is bumped whenever all sessions of a user are ended, and an
access token is accepted only while the version inside it equals the stored one.
"""
import sqlalchemy as sa
from alembic import op

revision = "d6b2a8c4e013"
down_revision = "c5a1f7d3e902"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("token_version", sa.Integer(), server_default="0", nullable=False))


def downgrade() -> None:
    op.drop_column("users", "token_version")
