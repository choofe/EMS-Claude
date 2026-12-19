"""redesign-lists: failure-type and restore-action lists, episode chips

Revision ID: b9e5d2f8a074
Revises: a8d4c1e7f963
Create Date: 2026-12-19

Three new tables and four demo list items (two failure types, two restore actions; all-groups items that MANAGEMENT can
deactivate or delete while unused). No existing row is changed. The downgrade refuses while any chip exists or while a list differs from the demo items (a configured catalogue is never dropped silently).
"""
from alembic import op
import sqlalchemy as sa

revision = "b9e5d2f8a074"
down_revision = "a8d4c1e7f963"
branch_labels = None
depends_on = None

_DEMO = {"failure_types": ["خرابی قطعه", "خارج شدن از تنظیم"], "restore_actions": ["تعویض قطعه", "تنظیم مجدد"]}
_FOLD = str.maketrans({"\u064a": "\u06cc", "\u0649": "\u06cc", "\u0643": "\u06a9", **{c: None for c in "\u200c\u200d\u200e\u200f\u0640\u061c"}})


def _key(name: str) -> str:  # same folding as app.core.normalize.fold_text for these plain words
    return "".join(name.translate(_FOLD).split()).lower()


def _list_table(name: str) -> None:
    op.create_table(
        name,
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("group_id", sa.Integer(), nullable=True),
        sa.Column("name", sa.String(length=50), nullable=False),
        sa.Column("name_key", sa.String(length=100), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["group_id"], ["groups.id"], name=op.f(f"fk_{name}_group_id_groups"), ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f(f"pk_{name}")),
        sa.UniqueConstraint("name_key", name=f"uq_{name}_name_key"),
    )
    op.create_index(op.f(f"ix_{name}_group_id"), name, ["group_id"], unique=False)


def upgrade() -> None:
    _list_table("failure_types")
    _list_table("restore_actions")
    op.create_table(
        "episode_tags",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("episode_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=8), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("failure_type_id", sa.Integer(), nullable=True),
        sa.Column("restore_action_id", sa.Integer(), nullable=True),
        sa.Column("other_text", sa.String(length=50), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.CheckConstraint("kind IN ('CAUSE', 'ACTION')", name=op.f("ck_episode_tags_kind_valid")),
        sa.CheckConstraint("position BETWEEN 1 AND 3", name=op.f("ck_episode_tags_position_valid")),
        sa.CheckConstraint("(kind = 'CAUSE' AND restore_action_id IS NULL) OR (kind = 'ACTION' AND failure_type_id IS NULL)",
                           name=op.f("ck_episode_tags_kind_matches_list")),
        sa.CheckConstraint("(CASE WHEN failure_type_id IS NULL THEN 0 ELSE 1 END + CASE WHEN restore_action_id IS NULL THEN 0 ELSE 1 END"
                           " + CASE WHEN other_text IS NULL THEN 0 ELSE 1 END) = 1", name=op.f("ck_episode_tags_item_xor_text")),
        sa.ForeignKeyConstraint(["episode_id"], ["failure_episodes.id"], name=op.f("fk_episode_tags_episode_id_failure_episodes"), ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["failure_type_id"], ["failure_types.id"], name=op.f("fk_episode_tags_failure_type_id_failure_types"), ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["restore_action_id"], ["restore_actions.id"], name=op.f("fk_episode_tags_restore_action_id_restore_actions"), ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_episode_tags")),
        sa.UniqueConstraint("episode_id", "kind", "position", name="uq_episode_tags_slot"),
    )
    op.create_index(op.f("ix_episode_tags_episode_id"), "episode_tags", ["episode_id"], unique=False)
    op.create_index(op.f("ix_episode_tags_failure_type_id"), "episode_tags", ["failure_type_id"], unique=False)
    op.create_index(op.f("ix_episode_tags_restore_action_id"), "episode_tags", ["restore_action_id"], unique=False)
    op.create_index("uq_episode_tags_failure_type", "episode_tags", ["episode_id", "failure_type_id"], unique=True,
                    postgresql_where=sa.text("failure_type_id IS NOT NULL"))
    op.create_index("uq_episode_tags_restore_action", "episode_tags", ["episode_id", "restore_action_id"], unique=True,
                    postgresql_where=sa.text("restore_action_id IS NOT NULL"))
    bind = op.get_bind()
    for table, names in _DEMO.items():
        for n in names:
            bind.execute(sa.text(f"INSERT INTO {table} (name, name_key) VALUES (:n, :k)"), {"n": n, "k": _key(n)})


def downgrade() -> None:
    bind = op.get_bind()
    if bind.execute(sa.text("SELECT 1 FROM episode_tags LIMIT 1")).first():
        raise RuntimeError("Episode chips exist; a downgrade would drop their history. Stop here.")
    for table, names in _DEMO.items():  # a configured list (added, renamed, deactivated or group item) is data of MANAGEMENT too
        rows = bind.execute(sa.text(f"SELECT name, group_id, is_active FROM {table}")).all()
        if sorted(rows) != sorted((n, None, True) for n in names):
            raise RuntimeError(f"The {table} list was changed by MANAGEMENT; a downgrade would drop it. Stop here.")
    op.drop_table("episode_tags")
    op.drop_table("restore_actions")
    op.drop_table("failure_types")
