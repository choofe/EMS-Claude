# path: backend/app/models/failure_episode.py
"""
Failure episode (redesign Rb, 2026-12-19): one stop of one piece of equipment, from the start of the work session of
the report that found it stopped to the end of the work session of the report that restored it.

* At most ONE open episode (`ended_at IS NULL`) per equipment, enforced by a partial unique index — the database is
  the last line of defence; the creation service also locks the equipment row first (`FOR UPDATE`).
* The times live ONLY here. Reports show them; they are corrected only by MANAGEMENT with a before/after audit record
  (a later letter), never through the normal report edit.
* `start_entered_at_restore`: no episode was open when the equipment was reported restored, so the start was entered
  at restore time (a data-quality share is reported later).
* `group_id` is a frozen snapshot of the equipment's group at open time, like `reports.group_id`.
"""
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, false, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.mixins import TimestampMixin


class FailureEpisode(TimestampMixin, Base):
    __tablename__ = "failure_episodes"
    __table_args__ = (
        CheckConstraint("ended_at IS NULL OR ended_at > started_at", name="ended_after_start"),
        Index("uq_failure_episodes_one_open", "equipment_id", unique=True,
              postgresql_where=text("ended_at IS NULL"), sqlite_where=text("ended_at IS NULL")),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    equipment_id: Mapped[int] = mapped_column(ForeignKey("equipment.id", ondelete="RESTRICT"), nullable=False, index=True)
    group_id: Mapped[int] = mapped_column(ForeignKey("groups.id", ondelete="RESTRICT"), nullable=False, index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    start_entered_at_restore: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false(), nullable=False)
