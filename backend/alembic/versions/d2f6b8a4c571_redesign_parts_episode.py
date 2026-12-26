"""redesign-parts-episode: material requests may name an equipment and join its open stop

Revision ID: d2f6b8a4c571
Revises: c1e5f7a9d360
Create Date: 2026-12-26

No new table or column: the built-in material request takes an OPTIONAL equipment, and `REQUEST` becomes a valid
`episode_role`. The downgrade refuses once a request was linked to a stop.
"""
from alembic import op
import sqlalchemy as sa

revision = "d2f6b8a4c571"
down_revision = "c1e5f7a9d360"
branch_labels = None
depends_on = None

_NAME = "ck_reports_episode_role_valid"


def _rule(roles: str) -> str:
    return ("(episode_id IS NULL AND episode_role IS NULL) OR "
            f"(episode_id IS NOT NULL AND episode_role IS NOT NULL AND episode_role IN ({roles}))")


def _replace(roles: str, equipment_mode: str) -> None:
    op.drop_constraint(op.f(_NAME), "reports", type_="check")
    op.create_check_constraint(op.f(_NAME), "reports", sa.text(_rule(roles)))
    op.execute(f"UPDATE report_types SET equipment_mode = '{equipment_mode}' WHERE kind = 'MATERIAL_REQUEST'")


def upgrade() -> None:
    _replace("'OPEN', 'SESSION', 'RESTORE', 'INSTANT', 'REQUEST'", "OPTIONAL")


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":  # no write between the check and the change
        op.execute("LOCK TABLE reports IN ACCESS EXCLUSIVE MODE")
    if bind.execute(sa.text("SELECT 1 FROM reports WHERE episode_role = 'REQUEST' LIMIT 1")).first():
        raise RuntimeError("Material requests are linked to stops; a downgrade would lose the links. Stop here.")
    _replace("'OPEN', 'SESSION', 'RESTORE', 'INSTANT'", "NONE")
