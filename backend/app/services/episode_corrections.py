"""MANAGEMENT-only corrections of a failure episode: its start, its end (closed episodes only) and its chips
(redesign-corrections). The times live ONLY on the episode (Handoff, Section 3); this is the one way to change them,
never the normal report edit.

Rules (every error is `422` unless noted; a failed correction writes nothing):
  * `reason` is mandatory (trimmed, at most 200 characters) and goes to the audit row.
  * `expected_updated_at` must equal the episode's `updated_at`; otherwise `409 episode_changed` (stale form).
  * An OPEN episode can only have its START corrected (`episode_open_cannot_close`): closing is the job of a restoring
    report. A CLOSED episode is never reopened here (`episode_reopen_not_allowed`: a separate, later design).
  * start < end, neither in the future, and the episode may not overlap another episode of the same equipment
    (`episode_overlap`; touching is fine; the older episode has priority, so whichever one is being corrected is refused).
  * COVERAGE GUARD: the episode must keep covering the work session of EVERY report attached to it (a report is never
    thrown out of its episode). A correction is accepted when every attached session stays inside the new times, so an
    episode can be extended and later shortened back as far as its reports allow; otherwise `episode_excludes_reports`
    lists ALL the reports (number, session, person-minutes, side). Because the boundaries of a new episode equal the
    session boundaries of its opening and closing reports, until report editing (`7d`) exists in practice only
    extending is possible. Proposing corrections of those reports, or turning them into Monitoring reports, is a later
    design. The same containment is enforced when a report CLOSES the episode (`end_before_attached_session`).
  * Chips: the whole new list replaces the old one (1..3, first = main). Causes are always required; actions only exist
    on a closed episode. Items already on the episode stay valid even if deactivated since; a NEW item must be active
    and in scope (`episode_tags.resolve`).
  * A correction that changes nothing is `422 no_change`. `start_entered_at_restore` is left as it was (it records how
    the episode was ORIGINALLY entered; Supervisor, 2026-12-19).

Lock order: equipment (FOR UPDATE) -> episode (FOR UPDATE) -> chip list items (FOR SHARE, id order) -> nothing else.
It is the order of report creation minus the report type, group and draft, and the draft is NEVER locked here. Report
creation for FAILURE reports takes the equipment lock first too, so a correction and a restore/open on the same
equipment are serialised and the overlap check needs no lock on other episodes.

Audit: `failure_episode.correct` with `reason`, `changed` (field names), `before` and `after` (times, chips and the
recomputed downtime on operating hours; `null` while open). No person or labor data is written to the audit.
"""
from datetime import datetime, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DomainError
from app.core.normalize import clean_text
from app.core.security import utcnow
from app.models.episode_lists import EpisodeTag, FailureType, RestoreAction
from app.models.equipment import Equipment
from app.models.failure_episode import FailureEpisode
from app.models.report import Report
from app.models.report_participant import ReportParticipant
from app.schemas.episodes import EpisodeCorrection
from app.services import episode_tags, failure_episodes
from app.services.audit import add_audit
from app.services.downtime import downtime_minutes
from app.services.runtime_settings import OperatingHours, get_operating_hours

MAX_REASON_LENGTH = 200


def _utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)  # SQLite drops the zone


async def _load_chips(db: AsyncSession, episode_id: int) -> list[tuple]:
    """(kind, item_id, text, current item name) ordered by kind and position."""
    out = []
    for kind, model, column in ((episode_tags.CAUSE, FailureType, EpisodeTag.failure_type_id),
                                (episode_tags.ACTION, RestoreAction, EpisodeTag.restore_action_id)):
        rows = (await db.execute(
            select(EpisodeTag.position, column, EpisodeTag.other_text, model.name)
            .outerjoin(model, model.id == column)
            .where(EpisodeTag.episode_id == episode_id, EpisodeTag.kind == kind).order_by(EpisodeTag.position))).all()
        out.append([(r[1], r[2], r[3]) for r in rows])
    return out


def _chip_view(rows: list[tuple]) -> list[dict]:
    return [{"item_id": i, "name": name, "text": text} for i, text, name in rows]


def _chip_tuple(rows: list[tuple]) -> tuple[episode_tags.Chip, ...]:
    return tuple(episode_tags.Chip(item_id=i) if i is not None else episode_tags.Chip(text=text) for i, text, _ in rows)


def _state(episode: FailureEpisode, causes: list[tuple], actions: list[tuple], hours: OperatingHours) -> dict:
    return {"started_at": _utc(episode.started_at).isoformat(),
            "ended_at": _utc(episode.ended_at).isoformat() if episode.ended_at else None,
            "causes": [c.audit() for c in _chip_tuple(causes)], "actions": [c.audit() for c in _chip_tuple(actions)],
            "downtime_minutes": downtime_minutes(episode.started_at, episode.ended_at, hours) if episode.ended_at else None}


async def _view(db: AsyncSession, episode: FailureEpisode, hours: OperatingHours) -> dict:
    causes, actions = await _load_chips(db, episode.id)
    return {"id": episode.id, "equipment_id": episode.equipment_id, "group_id": episode.group_id,
            "started_at": episode.started_at, "ended_at": episode.ended_at,
            "start_entered_at_restore": episode.start_entered_at_restore, "updated_at": episode.updated_at,
            "causes": _chip_view(causes), "actions": _chip_view(actions),
            "downtime_minutes": downtime_minutes(episode.started_at, episode.ended_at, hours) if episode.ended_at else None}


async def read_episode(db: AsyncSession, episode_id: int) -> dict:
    episode = await db.get(FailureEpisode, episode_id)
    if episode is None:
        raise DomainError("episode_not_found", 404)
    return await _view(db, episode, await get_operating_hours(db))


async def _coverage_violations(db: AsyncSession, episode_id: int, new_start: datetime, new_end: datetime | None) -> list[dict]:
    """Reports of the episode whose work session would fall outside [new_start, new_end].

    BOTH boundaries are always checked when any time is corrected, so a legacy episode whose unchanged boundary is already
    invalid (closed by an older writer before an attached session ended) is not carried through a one-sided correction."""
    rows = (await db.execute(select(Report.id, Report.report_number, Report.event_datetime, Report.ended_at)
                             .where(Report.episode_id == episode_id, Report.episode_role != failure_episodes.REQUEST)
                             .order_by(Report.id))).all()
    minutes = dict((await db.execute(select(ReportParticipant.report_id, func.sum(ReportParticipant.minutes))
                                     .where(ReportParticipant.report_id.in_([r.id for r in rows]))
                                     .group_by(ReportParticipant.report_id))).all()) if rows else {}
    bad = []
    for r in rows:
        begin = _utc(r.event_datetime)
        finish = _utc(r.ended_at) if r.ended_at else begin  # a session without an end counts as its start
        sides = [s for s, hit in (("START", begin < new_start),
                                  ("END", new_end is not None and finish > new_end)) if hit]
        if sides:
            bad.append({"report_id": r.id, "report_number": r.report_number, "started_at": begin.isoformat(),
                        "ended_at": _utc(r.ended_at).isoformat() if r.ended_at else None,
                        "person_minutes": int(minutes.get(r.id, 0)), "sides": sides})
    return bad


async def correct_episode(db: AsyncSession, *, actor_id: int, episode_id: int, body: EpisodeCorrection) -> dict:
    reason = clean_text(body.reason, max_length=MAX_REASON_LENGTH, code="invalid_reason")
    fields = body.model_fields_set
    if "ended_at" in fields and body.ended_at is None:
        raise DomainError("episode_reopen_not_allowed", 422)
    if "started_at" in fields and body.started_at is None:
        raise DomainError("invalid_started_at", 422)
    if "causes" in fields and body.causes is None or "actions" in fields and body.actions is None:
        raise DomainError("invalid_tags", 422)

    # Lock order: equipment -> episode. The equipment id of an episode never changes, so reading it unlocked is safe.
    equipment_id = (await db.execute(select(FailureEpisode.equipment_id).where(FailureEpisode.id == episode_id))).scalar_one_or_none()
    if equipment_id is None:
        raise DomainError("episode_not_found", 404)
    equipment = (await db.execute(select(Equipment).where(Equipment.id == equipment_id).with_for_update()
                                  .execution_options(populate_existing=True))).scalar_one()
    episode = (await db.execute(select(FailureEpisode).where(FailureEpisode.id == episode_id).with_for_update()
                                .execution_options(populate_existing=True))).scalar_one()
    if _utc(episode.updated_at) != _utc(body.expected_updated_at):
        raise DomainError("episode_changed", 409)

    hours = await get_operating_hours(db)
    old_causes, old_actions = await _load_chips(db, episode.id)
    before = _state(episode, old_causes, old_actions, hours)
    is_open = episode.ended_at is None
    now = utcnow()

    new_start = _utc(body.started_at) if "started_at" in fields else _utc(episode.started_at)
    new_end = _utc(body.ended_at) if "ended_at" in fields else (_utc(episode.ended_at) if episode.ended_at else None)
    if "ended_at" in fields and is_open:
        raise DomainError("episode_open_cannot_close", 422)
    start_changed = new_start != _utc(episode.started_at)
    end_changed = new_end != (_utc(episode.ended_at) if episode.ended_at else None)

    if start_changed or end_changed:
        if new_start > now or (new_end is not None and new_end > now):
            raise DomainError("episode_time_in_future", 422)
        if new_end is not None and new_end <= new_start:
            raise DomainError("end_before_start", 422)
        clash = select(FailureEpisode.id).where(FailureEpisode.equipment_id == equipment_id, FailureEpisode.id != episode.id,
                                                (FailureEpisode.ended_at.is_(None)) | (FailureEpisode.ended_at > new_start))
        if new_end is not None:
            clash = clash.where(FailureEpisode.started_at < new_end)
        if (await db.execute(clash.limit(1))).first():
            raise DomainError("episode_overlap", 422)
        bad = await _coverage_violations(db, episode.id, new_start, new_end)
        if bad:
            raise DomainError("episode_excludes_reports", 422, total=len(bad), reports=bad)  # all of them: `total` must reconcile

    # Chips: validated like report creation; the items already on the episode stay usable.
    groups = {equipment.group_id, episode.group_id}
    new_causes, new_actions = _chip_tuple(old_causes), _chip_tuple(old_actions)
    if "causes" in fields:
        if not body.causes:
            raise DomainError("failure_cause_required", 422)
        keep = frozenset(c.item_id for c in new_causes if c.item_id is not None)
        new_causes = await episode_tags.resolve(db, episode_tags.CAUSE, body.causes, group_ids=groups, keep_item_ids=keep)
    if "actions" in fields:
        if is_open:
            raise DomainError("failure_tags_not_allowed", 422, kind=episode_tags.ACTION, episode_role="OPEN")
        if not body.actions:
            raise DomainError("restore_action_required", 422)
        keep = frozenset(c.item_id for c in new_actions if c.item_id is not None)
        new_actions = await episode_tags.resolve(db, episode_tags.ACTION, body.actions, group_ids=groups, keep_item_ids=keep)

    changed = [name for name, hit in (("started_at", start_changed), ("ended_at", end_changed),
                                      ("causes", new_causes != _chip_tuple(old_causes)),
                                      ("actions", new_actions != _chip_tuple(old_actions))) if hit]
    if not changed:
        raise DomainError("no_change", 422)

    episode.started_at, episode.ended_at = new_start, new_end
    episode.updated_at = now  # chip-only corrections do not touch the row otherwise; the next stale form must see a change
    for kind, did_change, chips in ((episode_tags.CAUSE, "causes" in changed, new_causes),
                                    (episode_tags.ACTION, "actions" in changed, new_actions)):
        if did_change:  # delete first (executed now): the unit of work would insert before it deletes and hit the unique slot
            await db.execute(delete(EpisodeTag).where(EpisodeTag.episode_id == episode.id, EpisodeTag.kind == kind))
            episode_tags.save(db, episode.id, kind, chips)
    await db.flush()
    causes_rows, actions_rows = await _load_chips(db, episode.id)
    add_audit(db, actor_id=actor_id, action="failure_episode.correct", entity_type="failure_episode", entity_id=episode.id,
              metadata={"equipment_id": episode.equipment_id, "reason": reason, "changed": changed, "before": before,
                        "after": _state(episode, causes_rows, actions_rows, hours)})
    out = await _view(db, episode, hours)  # the snapshot of what THIS request wrote, built before the locks are released
    await db.commit()
    return out
