"""redesign-parts-lists: units and consumable parts

Revision ID: b4d8e2f6a931
Revises: a3f7c1d9b265
Create Date: 2026-12-25

Two new, empty tables. The downgrade refuses once anything was entered.
"""
from alembic import op
import sqlalchemy as sa

revision = "b4d8e2f6a931"
down_revision = "a3f7c1d9b265"
branch_labels = None
depends_on = None


def _common_columns():
    return [sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)]


def upgrade() -> None:
    op.create_table(
        "units",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(30), nullable=False),
        sa.Column("name_key", sa.String(60), nullable=False),
        *_common_columns(),
        sa.PrimaryKeyConstraint("id", name="pk_units"),
        sa.UniqueConstraint("name_key", name="uq_units_name_key"),
    )
    op.create_table(
        "parts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("group_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("name_key", sa.String(160), nullable=False),
        sa.Column("unit_id", sa.Integer(), nullable=False),
        *_common_columns(),
        sa.PrimaryKeyConstraint("id", name="pk_parts"),
        sa.ForeignKeyConstraint(["group_id"], ["groups.id"], name="fk_parts_group_id_groups", ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["unit_id"], ["units.id"], name="fk_parts_unit_id_units", ondelete="RESTRICT"),
    )
    op.create_index("ix_parts_group_id", "parts", ["group_id"])
    op.create_index("ix_parts_unit_id", "parts", ["unit_id"])
    op.create_index("uq_parts_common_name", "parts", ["name_key"], unique=True,
                    postgresql_where=sa.text("group_id IS NULL"))
    op.create_index("uq_parts_group_name", "parts", ["group_id", "name_key"], unique=True,
                    postgresql_where=sa.text("group_id IS NOT NULL"))


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":  # no write between the emptiness checks and the drops
        op.execute("LOCK TABLE parts, units IN ACCESS EXCLUSIVE MODE")
    for table in ("parts", "units"):
        if bind.execute(sa.text(f"SELECT 1 FROM {table} LIMIT 1")).first():
            raise RuntimeError(f"The {table} list has entries; a downgrade would destroy them. Stop here.")
    op.drop_table("parts")
    op.drop_table("units")
