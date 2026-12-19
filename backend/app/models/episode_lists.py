# path: backend/app/models/episode_lists.py
"""
Failure-type and restore-action lists and the chips a failure episode carries (redesign-lists, 2026-12-19).

* Each list item has an `id` and a unique name key (`name_key`: the name folded the way people mistype Persian text),
  so a rename is ONE update: every chip and every statistic points at the id and follows it.
* `group_id` NULL means «usable in every group» (the two demo items of the migration are such items); a value limits the
  item to one group. It never changes after creation.
* `EpisodeTag` is one chip of one episode: `kind` CAUSE (failure type, set when the episode is opened) or ACTION
  (restore action, set when it is closed), `position` 1..3 (1 = the main cause / main action, the only one counted in the
  headline statistics), and EITHER a list item OR a short free text («سایر»). The CHECKs below keep that exactly-one rule
  in the database too.
* A list item that has ever been used is never deleted (RESTRICT); it is deactivated instead.
"""
from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import SoftDeleteMixin, TimestampMixin

MAX_ITEM_NAME_LENGTH = 50
MAX_TAGS_PER_KIND = 3


class _ListItem(TimestampMixin, SoftDeleteMixin):
    id: Mapped[int] = mapped_column(primary_key=True)
    group_id: Mapped[int | None] = mapped_column(ForeignKey("groups.id", ondelete="RESTRICT"), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(MAX_ITEM_NAME_LENGTH), nullable=False)
    name_key: Mapped[str] = mapped_column(String(MAX_ITEM_NAME_LENGTH * 2), nullable=False)


class FailureType(_ListItem, Base):
    __tablename__ = "failure_types"
    __table_args__ = (UniqueConstraint("name_key", name="uq_failure_types_name_key"),)


class RestoreAction(_ListItem, Base):
    __tablename__ = "restore_actions"
    __table_args__ = (UniqueConstraint("name_key", name="uq_restore_actions_name_key"),)


class EpisodeTag(TimestampMixin, Base):
    __tablename__ = "episode_tags"
    __table_args__ = (
        CheckConstraint("kind IN ('CAUSE', 'ACTION')", name="kind_valid"),
        CheckConstraint("position BETWEEN 1 AND 3", name="position_valid"),
        CheckConstraint("(kind = 'CAUSE' AND restore_action_id IS NULL) OR (kind = 'ACTION' AND failure_type_id IS NULL)",
                        name="kind_matches_list"),
        CheckConstraint("(CASE WHEN failure_type_id IS NULL THEN 0 ELSE 1 END + CASE WHEN restore_action_id IS NULL THEN 0 ELSE 1 END"
                        " + CASE WHEN other_text IS NULL THEN 0 ELSE 1 END) = 1", name="item_xor_text"),
        UniqueConstraint("episode_id", "kind", "position", name="uq_episode_tags_slot"),
        Index("uq_episode_tags_failure_type", "episode_id", "failure_type_id", unique=True,
              postgresql_where=text("failure_type_id IS NOT NULL"), sqlite_where=text("failure_type_id IS NOT NULL")),
        Index("uq_episode_tags_restore_action", "episode_id", "restore_action_id", unique=True,
              postgresql_where=text("restore_action_id IS NOT NULL"), sqlite_where=text("restore_action_id IS NOT NULL")),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    episode_id: Mapped[int] = mapped_column(ForeignKey("failure_episodes.id", ondelete="RESTRICT"), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    position: Mapped[int] = mapped_column(nullable=False)
    failure_type_id: Mapped[int | None] = mapped_column(ForeignKey("failure_types.id", ondelete="RESTRICT"), nullable=True, index=True)
    restore_action_id: Mapped[int | None] = mapped_column(ForeignKey("restore_actions.id", ondelete="RESTRICT"), nullable=True, index=True)
    other_text: Mapped[str | None] = mapped_column(String(MAX_ITEM_NAME_LENGTH), nullable=True)
