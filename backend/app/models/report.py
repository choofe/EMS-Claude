# path: backend/app/models/report.py
"""
Core report record (spec sections 14, 16, 17; Phase 0 decision #6;
2026-09-27 schema decisions).

Two independently-tracked timestamps, per spec section 17:
  - event_datetime: user-declared, WHEN the maintenance actually
    happened. Editable — USER within the configured edit window
    (system_settings), EXPERT/MANAGEMENT unlimited (Phase 0 #5) — but
    editing it never touches report_jalali_year (see below).
  - created_at (from TimestampMixin): the real system-clock moment the
    row was inserted. Has NO update path anywhere in the application —
    not exposed on any edit form or API field. Protected for both
    security and future audit purposes (know exactly when a report was
    actually filed).

report_jalali_year is derived from created_at and frozen at INSERT
time (set by application code in the Phase 6 create-report service,
not a DB trigger, since jdatetime conversion lives in Python). It is
never recomputed even if event_datetime is later edited into a
different year — a report's number must not become inconsistent
after the fact.

group_id is an independent snapshot of equipment.group_id taken at
creation time, then frozen forever — NOT re-derived if the equipment
is later reassigned to a different group. This is what makes
group-scoped visibility "just work" for equipment that changes groups
(2026-09-27 decision, see equipment.py): all authorization / analytics
/ history queries scoped by group MUST filter on reports.group_id,
never on equipment.group_id.

is_locked / locked_at / locked_by: Phase 0 decision #6. Once locked,
the report is frozen against ALL edits, including Management's, until
an explicit "unlock" action — implemented (Phase 7) as its own audited
operation, not by clearing these columns directly from an edit form.

is_active: soft delete (Management-only, Phase 7). ON DELETE RESTRICT
everywhere means a report can never be physically removed while any
report_participants / audit_logs rows still reference it.
"""
from datetime import datetime

from sqlalchemy import false as sa_false
from sqlalchemy import CheckConstraint, ForeignKeyConstraint, UniqueConstraint, Boolean, DateTime, ForeignKey, Integer, String, Text, false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.mixins import SoftDeleteMixin, TimestampMixin


class Report(TimestampMixin, SoftDeleteMixin, Base):
    __tablename__ = "reports"
    __table_args__ = (
        CheckConstraint("equipment_id IS NOT NULL OR is_general", name="equipment_or_general"),
        # Idempotency (2026-10-24): a retried submit (lost response, flaky Wi-Fi) quoting the same key returns the SAME report
        # instead of creating a second one. NULLs (API clients that send no key) never collide.
        # The work session of a report: it ends after it starts, and a date-only report ("time unknown") has no end.
        CheckConstraint("ended_at IS NULL OR ended_at > event_datetime", name="ended_after_start"),
        CheckConstraint("NOT time_unknown OR ended_at IS NULL", name="time_unknown_no_end"),
        # Failure episode link (set by the backend on built-in FAILURE reports only): both columns or neither.
        CheckConstraint("(episode_id IS NULL AND episode_role IS NULL) OR "
                        "(episode_id IS NOT NULL AND episode_role IS NOT NULL AND episode_role IN ('OPEN', 'SESSION', 'RESTORE', 'INSTANT', 'REQUEST'))",
                        name="episode_role_valid"),
        # Follow-up (redesign-followup): a mark is both columns or neither, and only on a report that asks for follow-up.
        CheckConstraint("(followup_done_at IS NULL AND followup_done_by IS NULL) OR "
                        "(followup_done_at IS NOT NULL AND followup_done_by IS NOT NULL AND followup_requested)",
                        name="followup_mark_valid"),
        UniqueConstraint("created_by", "client_request_id", name="uq_reports_created_by_client_request_id"),
        # redesign-request-link: the pair (id, group_id) is referenced so that a request and its source share a group.
        UniqueConstraint("id", "group_id", name="uq_reports_id_group_id"),
        ForeignKeyConstraint(["source_report_id", "group_id"], ["reports.id", "reports.group_id"],
                             name="fk_reports_source_same_group", ondelete="RESTRICT"),
        CheckConstraint("source_report_id IS NULL OR source_report_id <> id", name="source_not_self"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    report_number: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    client_request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)

    # NULL only for "general" reports (type.equipment_mode != REQUIRED); see ck_reports_equipment_or_general.
    equipment_id: Mapped[int | None] = mapped_column(
        ForeignKey("equipment.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    # Frozen snapshot at creation time — see module docstring. Independent
    # of equipment.group_id, which may change later.
    group_id: Mapped[int] = mapped_column(
        ForeignKey("groups.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    report_type_id: Mapped[int] = mapped_column(
        ForeignKey("report_types.id", ondelete="RESTRICT"), nullable=False
    )

    event_datetime: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    # End of THIS report's work session (not of any failure); NULL when not asked or not known.
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # True for a date-only report: event_datetime then holds 08:00 Asia/Tehran of that date as a placeholder, and no
    # screen may present it as a real time.
    time_unknown: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false(), nullable=False)
    # Failure episode (redesign Rb): set by the backend only. Role: OPEN = reported stopped and opened the episode;
    # SESSION = a work session on an open episode, still stopped; RESTORE = closed an open episode; INSTANT = no episode
    # was open and the equipment was fixed on the spot (opened and closed by this one report); REQUEST = a material request
    # filed while the stop was open: only linked to it, never a work session and not held to its time bounds.
    episode_id: Mapped[int | None] = mapped_column(ForeignKey("failure_episodes.id", ondelete="RESTRICT"), nullable=True, index=True)
    episode_role: Mapped[str | None] = mapped_column(String(16), nullable=True)
    # The report a material request was made from; written at creation only (app/services/report_links.py).
    source_report_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    # Frozen at creation from created_at's Jalali year — never recomputed.
    report_jalali_year: Mapped[int] = mapped_column(Integer, nullable=False)

    created_by: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    description: Mapped[str] = mapped_column(Text, nullable=False)

    # Snapshot (like group_id) of "type did not require equipment" at creation; lets lists tell general reports
    # apart without a join and keeps their meaning stable if the type's setting is edited later.
    is_general: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false(), nullable=False)

    is_locked: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    locked_by: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=True
    )

    # Set at creation from the type's followup_mode (and the author's choice when OPTIONAL); never edited by the mark.
    followup_requested: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false(), nullable=False)
    followup_done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    followup_done_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=True)

    equipment: Mapped["Equipment | None"] = relationship(back_populates="reports")
    group: Mapped["Group"] = relationship(foreign_keys=[group_id])
    report_type: Mapped["ReportType"] = relationship(back_populates="reports")
    creator: Mapped["User"] = relationship(foreign_keys=[created_by])
    locker: Mapped["User | None"] = relationship(foreign_keys=[locked_by])
    follow_upper: Mapped["User | None"] = relationship(foreign_keys=[followup_done_by])
    participants: Mapped[list["ReportParticipant"]] = relationship(back_populates="report")
