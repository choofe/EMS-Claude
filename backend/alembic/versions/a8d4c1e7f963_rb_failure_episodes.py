"""redesign Rb: failure episodes and the report-to-episode link

Revision ID: a8d4c1e7f963
Revises: e7c3a9d5b184
Create Date: 2026-12-19

New table failure_episodes (one open episode per equipment, partial unique index) and reports.episode_id / episode_role.
No existing row is changed: old reports have no episode. The downgrade refuses while any episode exists (history is
never dropped silently).
"""
from alembic import op
import sqlalchemy as sa

revision = "a8d4c1e7f963"
down_revision = "e7c3a9d5b184"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "failure_episodes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("equipment_id", sa.Integer(), nullable=False),
        sa.Column("group_id", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("start_entered_at_restore", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint("ended_at IS NULL OR ended_at > started_at", name=op.f("ck_failure_episodes_ended_after_start")),
        sa.ForeignKeyConstraint(["equipment_id"], ["equipment.id"], name=op.f("fk_failure_episodes_equipment_id_equipment"), ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["group_id"], ["groups.id"], name=op.f("fk_failure_episodes_group_id_groups"), ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_failure_episodes")),
    )
    op.create_index(op.f("ix_failure_episodes_equipment_id"), "failure_episodes", ["equipment_id"], unique=False)
    op.create_index(op.f("ix_failure_episodes_group_id"), "failure_episodes", ["group_id"], unique=False)
    op.create_index("uq_failure_episodes_one_open", "failure_episodes", ["equipment_id"], unique=True,
                    postgresql_where=sa.text("ended_at IS NULL"))

    op.add_column("reports", sa.Column("episode_id", sa.Integer(), nullable=True))
    op.add_column("reports", sa.Column("episode_role", sa.String(length=16), nullable=True))
    op.create_foreign_key(op.f("fk_reports_episode_id_failure_episodes"), "reports", "failure_episodes", ["episode_id"], ["id"], ondelete="RESTRICT")
    op.create_index(op.f("ix_reports_episode_id"), "reports", ["episode_id"], unique=False)
    op.create_check_constraint(
        op.f("ck_reports_episode_role_valid"), "reports",
        sa.text("(episode_id IS NULL AND episode_role IS NULL) OR "
                "(episode_id IS NOT NULL AND episode_role IS NOT NULL AND episode_role IN ('OPEN', 'SESSION', 'RESTORE', 'INSTANT'))"))


def downgrade() -> None:
    if op.get_bind().execute(sa.text("SELECT 1 FROM failure_episodes LIMIT 1")).first():
        raise RuntimeError("Failure episodes exist; a downgrade would drop their history. Stop here.")
    op.drop_constraint(op.f("ck_reports_episode_role_valid"), "reports", type_="check")
    op.drop_index(op.f("ix_reports_episode_id"), table_name="reports")
    op.drop_constraint(op.f("fk_reports_episode_id_failure_episodes"), "reports", type_="foreignkey")
    op.drop_column("reports", "episode_role")
    op.drop_column("reports", "episode_id")
    op.drop_index("uq_failure_episodes_one_open", table_name="failure_episodes")
    op.drop_index(op.f("ix_failure_episodes_group_id"), table_name="failure_episodes")
    op.drop_index(op.f("ix_failure_episodes_equipment_id"), table_name="failure_episodes")
    op.drop_table("failure_episodes")
