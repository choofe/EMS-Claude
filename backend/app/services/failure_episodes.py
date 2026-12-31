"""Failure-episode rules for a built-in FAILURE report (redesign Rb). Called by `report_creation` while the equipment
row is locked `FOR UPDATE`, so the state read here cannot change before the report commits.

The equipment's state always comes from the database. The client only says which state it SAW (`expected_episode_id`:
the open episode's id, or null for "none open"); a different answer is `409 failure_state_changed` and the form
recomputes its mandatory fields. The four situations (every report picks exactly ONE outcome):

  open episode? | outcome   | role     | effect                                    | mandatory besides the generic rules
  --------------+-----------+----------+-------------------------------------------+------------------------------------
  no            | RESTORED  | INSTANT  | opens AND closes an episode, flagged      | end, labor (>= 1 person)
                |           |          | `start_entered_at_restore`                |
  no            | STOPPED   | OPEN     | opens an episode (start = this session's) | end, labor; OR `stop_notice_only`:
                |           |          |                                           | then NO end and NO labor
  yes           | STOPPED   | SESSION  | attaches; the episode stays open          | end, labor
  yes           | RESTORED  | RESTORE  | closes it (end = this session's end)      | end, labor

The episode's start is the start of the session of the opening report, or an EARLIER time the author gives when the stop
began before the work (`stop_started_at`, redesign-stop-time; OPEN with work and INSTANT only), and its end the end of the session of the closing
one; the report's own session start is always asked. Lock order of the whole creation:
equipment -> report type -> [group] -> draft -> episode (here) -> report_sequences (the order the code takes; a later episode-correction path must take equipment -> episode and never the draft). Descriptions stay mandatory text here
(the lists of redesign-lists add chips, never replace the description).
"""
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DomainError
from app.models.failure_episode import FailureEpisode
from app.models.report import Report
from app.services import episode_causes, episode_tags
from app.services.audit import add_audit

OPEN, SESSION, RESTORE, INSTANT = "OPEN", "SESSION", "RESTORE", "INSTANT"
# A material request on an open stop (redesign-parts-episode): listed under the episode, but no work session. Every rule
# that reasons about the sessions of an episode (coverage, latest end, overlap, labor) must leave this role out.
REQUEST = "REQUEST"
OUTCOMES = ("STOPPED", "RESTORED")


@dataclass(frozen=True)
class FailurePlan:
    role: str
    episode: FailureEpisode | None  # the open episode this report attaches to / closes; None for OPEN and INSTANT
    causes: tuple[episode_tags.Chip, ...] = ()   # chips written on the episode when this report OPENS it (OPEN, INSTANT)
    actions: tuple[episode_tags.Chip, ...] = ()  # chips written when this report CLOSES it (RESTORE, INSTANT)
    stop_started: datetime | None = None  # stop start earlier than the work (OPEN, INSTANT); None = with the work
    cause_change: episode_causes.Change | None = None  # RESTORE only: the closing author changed the causes


async def open_episode(db: AsyncSession, equipment_id: int, *, lock: bool) -> FailureEpisode | None:
    stmt = select(FailureEpisode).where(FailureEpisode.equipment_id == equipment_id, FailureEpisode.ended_at.is_(None))
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    return (await db.execute(stmt)).scalar_one_or_none()


async def plan_failure(db: AsyncSession, equipment_id: int, *, group_id: int, outcome: str | None, expected_episode_id: int | None,
                       event: datetime, ended: datetime | None, participant_count: int,
                       causes: list, actions: list, notice_only: bool = False,
                       stop_started: datetime | None = None, expected_causes: list | None = None,
                       equipment_group_id: int | None = None) -> FailurePlan:
    if outcome is None:
        raise DomainError("failure_outcome_required", 422)
    episode = await open_episode(db, equipment_id, lock=True)
    if (episode.id if episode else None) != expected_episode_id:
        raise DomainError("failure_state_changed", 409, open_episode_id=episode.id if episode else None)
    restored = outcome == "RESTORED"
    role = (RESTORE if restored else SESSION) if episode else (INSTANT if restored else OPEN)
    if notice_only:  # «only announcing the stop» (redesign-notice): no work is recorded, so neither an end nor labor
        if role != OPEN:
            raise DomainError("stop_notice_not_allowed", 422, episode_role=role)
        if ended is not None:
            raise DomainError("stop_notice_with_end", 422)
        if participant_count:
            raise DomainError("stop_notice_with_labor", 422)
    else:  # every other failure report records work
        if ended is None:
            raise DomainError("ended_at_required", 422)
        if participant_count < 1:
            raise DomainError("labor_required", 422)
    if stop_started is not None:
        if role not in (OPEN, INSTANT) or notice_only:  # an existing stop is only moved by a correction
            raise DomainError("stop_start_not_allowed", 422, episode_role=role)
        if stop_started >= event:
            raise DomainError("stop_start_not_before_work", 422)
    if episode is not None and ended is not None:
        started = episode.started_at if episode.started_at.tzinfo else episode.started_at.replace(tzinfo=timezone.utc)  # SQLite drops the zone
        if ended <= started:
            raise DomainError("end_before_episode_start", 422, episode_started_at=started.isoformat())
        if event < started:
            # A work session on a failure lies INSIDE its episode (Supervisor, 2026-12-20). A failure may have begun before the
            # opening report, but then MANAGEMENT widens the episode (redesign-corrections); the report keeps its real time.
            raise DomainError("report_starts_before_episode", 422, episode_started_at=started.isoformat())
    if role == RESTORE:
        # The closing end must not cut off a session already attached to the episode (the opening report's, a work session's):
        # a report is never thrown out of its episode. Needed since MANAGEMENT can move the start back (redesign-corrections):
        # `ended > episode start` alone no longer proves it. A session without an end counts as its start.
        latest = (await db.execute(select(func.max(func.coalesce(Report.ended_at, Report.event_datetime)))
                                   .where(Report.episode_id == episode.id, Report.episode_role != REQUEST))).scalar_one_or_none()
        if latest is not None:
            latest = latest if latest.tzinfo else latest.replace(tzinfo=timezone.utc)
            if ended < latest:
                raise DomainError("end_before_attached_session", 422)  # no timestamp: it may come from a report the caller cannot read
    # Chips (redesign-lists): the cause belongs to the report that opens the episode, the action to the one that closes it;
    # a work session (SESSION) carries neither. A closing report does not re-ask the cause, but may CHANGE it (kpi-cause-edit)
    # by sending the new causes together with the ones it saw.
    cause_change = None
    if expected_causes is not None:
        if role != RESTORE:
            raise DomainError("failure_tags_not_allowed", 422, kind=episode_tags.CAUSE, episode_role=role)
        cause_change = await episode_causes.plan_change(db, episode, causes, expected_causes,
                                                        equipment_group_id=equipment_group_id or group_id)
        causes = []
    for kind, raw, needed, missing in ((episode_tags.CAUSE, causes, role in (OPEN, INSTANT), "failure_cause_required"),
                                       (episode_tags.ACTION, actions, role in (RESTORE, INSTANT), "restore_action_required")):
        if raw and not needed:
            raise DomainError("failure_tags_not_allowed", 422, kind=kind, episode_role=role)
        if needed and not raw:
            raise DomainError(missing, 422)
    groups = {group_id} | ({episode.group_id} if episode else set())  # equipment's group now + the group frozen on the episode
    chips_causes = await episode_tags.resolve(db, episode_tags.CAUSE, causes, group_ids=groups)
    chips_actions = await episode_tags.resolve(db, episode_tags.ACTION, actions, group_ids=groups)
    if role in (OPEN, INSTANT):  # a new episode never overlaps an earlier one of the same equipment (adjacent is fine)
        clash = select(FailureEpisode.id).where(FailureEpisode.equipment_id == equipment_id, FailureEpisode.ended_at > (stop_started or event))
        if role == INSTANT:
            clash = clash.where(FailureEpisode.started_at < ended)
        if (await db.execute(clash.limit(1))).first():
            raise DomainError("episode_overlap", 422)
    return FailurePlan(role, episode, chips_causes, chips_actions, stop_started, cause_change)


def apply_plan(db: AsyncSession, plan: FailurePlan, *, equipment_id: int, group_id: int, event: datetime,
               ended: datetime | None) -> FailureEpisode:
    """Opens and/or closes the episode (the caller flushes). OPEN and INSTANT insert a new row; RESTORE closes."""
    if plan.role in (OPEN, INSTANT):
        episode = FailureEpisode(equipment_id=equipment_id, group_id=group_id, started_at=plan.stop_started or event,
                                 ended_at=ended if plan.role == INSTANT else None,
                                 start_entered_at_restore=plan.role == INSTANT)
        db.add(episode)
        return episode
    if plan.role == RESTORE:
        plan.episode.ended_at = ended
    return plan.episode


def save_tags(db: AsyncSession, plan: FailurePlan, episode: FailureEpisode) -> None:
    """Writes the chips (the caller has flushed the episode, so it has an id)."""
    episode_tags.save(db, episode.id, episode_tags.CAUSE, plan.causes)
    episode_tags.save(db, episode.id, episode_tags.ACTION, plan.actions)


def audit_plan(db: AsyncSession, plan: FailurePlan, episode: FailureEpisode, *, actor_id: int, report_id: int) -> None:
    def row(action: str, ended_at: datetime | None, chips: tuple, key: str) -> None:
        add_audit(db, actor_id=actor_id, action=action, entity_type="failure_episode", entity_id=episode.id,
                  metadata={"equipment_id": episode.equipment_id, "report_id": report_id,
                            "started_at": episode.started_at.isoformat(),
                            "ended_at": ended_at.isoformat() if ended_at else None,
                            "start_entered_at_restore": episode.start_entered_at_restore,
                            "start_before_work": plan.stop_started is not None,
                            key: [c.audit() for c in chips]})
    if plan.role in (OPEN, INSTANT):
        row("failure_episode.open", None, plan.causes, "causes")  # at the moment of opening the episode had no end, even when INSTANT closes it at once
    if plan.role in (RESTORE, INSTANT):
        row("failure_episode.close", episode.ended_at, plan.actions, "actions")
