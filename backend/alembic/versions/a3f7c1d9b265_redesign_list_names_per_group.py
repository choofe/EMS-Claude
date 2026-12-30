"""redesign-expert-lists: a list item's name is unique per group, not in the whole list

Revision ID: a3f7c1d9b265
Revises: c7f2a9d4e610
Create Date: 2026-12-25

Two groups may each have their own «کنتاکتور». The database keeps names unique among the all-groups items and inside each
group; «an all-groups name equals no group's name» is kept by the service. The downgrade refuses while two items share a
name.
"""
from alembic import op
import sqlalchemy as sa

revision = "a3f7c1d9b265"
down_revision = "c7f2a9d4e610"
branch_labels = None
depends_on = None

_TABLES = ("failure_types", "restore_actions")


def upgrade() -> None:
    for table in _TABLES:
        op.drop_constraint(f"uq_{table}_name_key", table, type_="unique")
        op.create_index(f"uq_{table}_common_name", table, ["name_key"], unique=True,
                        postgresql_where=sa.text("group_id IS NULL"))
        op.create_index(f"uq_{table}_group_name", table, ["group_id", "name_key"], unique=True,
                        postgresql_where=sa.text("group_id IS NOT NULL"))


def downgrade() -> None:
    bind = op.get_bind()
    for table in _TABLES:
        if bind.execute(sa.text(f"SELECT 1 FROM {table} GROUP BY name_key HAVING count(*) > 1 LIMIT 1")).first():
            raise RuntimeError(f"Two {table} items share a name; a downgrade cannot keep them. Stop here.")
    for table in _TABLES:
        op.drop_index(f"uq_{table}_group_name", table_name=table)
        op.drop_index(f"uq_{table}_common_name", table_name=table)
        op.create_unique_constraint(f"uq_{table}_name_key", table, ["name_key"])
