"""Derived failure summary (redesign-failure-summary): the stopped-equipment list, one episode in full, and the failure
state of one equipment. NOTHING is copied or stored; every figure is computed from the episode and its reports.

Visibility (decided in the query, never by the UI; Handoff, Section 3 «Failure summary»):
  * An episode is visible like a report: `report.view` scope against `failure_episodes.group_id` (the frozen group).
  * The reports listed under an episode are filtered by the SAME rule as the reports list (`report_views._visible`).
  * Labor: exactly `report_views._item` (`can_see_all_labor`): a viewer gets `total_minutes`/`people_count` of a report only
    where the reports list would give them, and always his own row. `person_minutes_total` exists only when EVERY report
    of the episode is visible AND fully labor-visible to the viewer; otherwise `None` (a partial sum would mislead and
    would leak the size of hidden work). A USER therefore sees only `my_minutes_total` of reports he is part of.
  * Overlap mark (redesign-notice): given only when the ROLE's labor scope is ALL or GROUPS, never decided by
    `can_see_all_labor`, which is also true for a USER's own report. A USER gets `null` whatever the data is.
  * No mobile numbers and no participant rows or names: a report row carries its creator exactly as the reports list does
    (the viewer may see that report anyway).

Open episodes (Supervisor, 2026-12-20): the list and the equipment page show the stop «until now»
(`downtime_so_far_minutes`); statistics may use only `counted_downtime_minutes`, which stops at the end of the previous
Tehran day, because a report written today may still close the episode. An episode that began today counts 0.
"""
from datetime import datetime, time, timedelta, timezone

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DomainError
from app.core.jalali import BUSINESS_TZ, to_business_time
from app.core.permissions import Capability as C, Principal, Scope
from app.core.scoping import apply_equipment_scope
from app.core.security import utcnow
from app.models import Equipment, Group, Report
from app.models.failure_episode import FailureEpisode
from app.services import episode_causes, episode_tags, report_parts
from app.services.downtime import downtime_minutes
from app.services.failure_episodes import REQUEST
from app.services.report_views import _item, _loaded, _participants, _visible, can_see_all_labor
from app.services.runtime_settings import OperatingHours, get_operating_hours

MAX_STOPPED = 200
RECENT_CLOSED = 5


def _utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def stats_cutoff(now: datetime) -> datetime:
    """Midnight (start of today, `Asia/Tehran`) as a UTC instant = the end of the previous day."""
    local = to_business_time(now)
    return datetime.combine(local.date(), time(0, 0), tzinfo=BUSINESS_TZ).astimezone(timezone.utc)


def _episode_visible(principal: Principal):
    scope = principal.scope(C.REPORT_VIEW)
    if scope is Scope.ALL:
        return FailureEpisode.id.is_not(None)
    if scope is Scope.GROUPS:
        return FailureEpisode.group_id.in_(sorted(principal.group_ids))
    raise DomainError("forbidden", 403)


def _figures(ep: FailureEpisode, hours: OperatingHours, now: datetime, cutoff: datetime) -> dict:
    if ep.ended_at is not None:
        whole = downtime_minutes(ep.started_at, ep.ended_at, hours)
        return {"operating_day_minutes": hours.end_minute - hours.start_minute, "downtime_minutes": whole, "downtime_so_far_minutes": None, "counted_downtime_minutes": whole}
    so_far = downtime_minutes(ep.started_at, now, hours)
    return {"operating_day_minutes": hours.end_minute - hours.start_minute, "downtime_minutes": so_far, "downtime_so_far_minutes": so_far,
            "counted_downtime_minutes": downtime_minutes(ep.started_at, cutoff, hours)}


async def _fingerprint(db: AsyncSession, ids: list[int]) -> tuple:
    """What can change under a reader between its separate reads: each episode's end and its number of active reports."""
    if not ids:
        return ()
    ends = dict((await db.execute(select(FailureEpisode.id, FailureEpisode.ended_at).where(FailureEpisode.id.in_(ids)))).all())
    counts = dict((await db.execute(select(Report.episode_id, func.count()).where(Report.episode_id.in_(ids), Report.is_active.is_(True))
                                    .group_by(Report.episode_id))).all())
    return tuple((i, ends.get(i), counts.get(i, 0)) for i in sorted(ids))


async def _episodes_with_context(db: AsyncSession, principal: Principal, episodes: list[FailureEpisode], *,
                                 with_reports: bool, with_marks: bool = True) -> list[dict]:
    """Build the summaries from several reads and publish them only if the episode's END and its number of active reports did
    not change meanwhile, retrying a few times: a response never shows an open episode beside its committed RESTORE report,
    nor a «complete» flag that was true only for an older read. This is a guard against those two torn states, NOT a
    snapshot: other data (participant minutes, a report's group, chip rows) can still change between the reads. After the
    last retry the latest build is returned."""
    ids = [e.id for e in episodes]
    out: list[dict] = []
    for _ in range(3):
        before = await _fingerprint(db, ids)
        out = await _build(db, principal, episodes, with_reports=with_reports, with_marks=with_marks)
        if await _fingerprint(db, ids) == before:
            return out
        if ids:
            episodes = list((await db.execute(select(FailureEpisode).where(FailureEpisode.id.in_(ids)).order_by(FailureEpisode.started_at, FailureEpisode.id)
                                              .execution_options(populate_existing=True))).scalars())
    return out


def _overlaps(principal: Principal, reports: list[Report]) -> dict[int, list[dict] | None]:
    """Marks the LATER-submitted report (higher id: creation is serialised by the equipment lock) of each pair whose sessions
    intersect; touching is not overlap and a report without an end is left out. `reports` are already only those the viewer
    may see (`_visible`), so a mark never names a hidden report."""
    if principal.scope(C.LABOR_VIEW) not in (Scope.ALL, Scope.GROUPS):  # USER: nothing, not even on his own reports
        return {r.id: None for r in reports}
    out: dict[int, list[dict]] = {r.id: [] for r in reports}
    timed = sorted((r for r in reports if r.ended_at is not None), key=lambda r: r.id)
    for i, later in enumerate(timed):
        out[later.id] = [{"id": r.id, "report_number": r.report_number} for r in timed[:i]
                         if _utc(r.event_datetime) < _utc(later.ended_at) and _utc(later.event_datetime) < _utc(r.ended_at)]
    return out


async def _build(db: AsyncSession, principal: Principal, episodes: list[FailureEpisode], *,
                 with_reports: bool, with_marks: bool) -> list[dict]:
    hours, now = await get_operating_hours(db), utcnow()
    cutoff = stats_cutoff(now)
    chips = await episode_tags.read(db, [e.id for e in episodes])
    eq = {e.id: e for e in (await db.execute(select(Equipment).where(Equipment.id.in_({x.equipment_id for x in episodes})))).scalars()} if episodes else {}
    gr = {g.id: g for g in (await db.execute(select(Group).where(Group.id.in_({x.group_id for x in episodes})))).scalars()} if episodes else {}
    reports: dict[int, list[Report]] = {e.id: [] for e in episodes}
    total_counts: dict[int, int] = {}
    work_counts: dict[int, int] = {}  # active reports that record work, visible or not
    if episodes:
        ids = [e.id for e in episodes]
        counted = (await db.execute(select(Report.episode_id, func.count(), func.sum(case((Report.episode_role != REQUEST, 1), else_=0)))
                                    .where(Report.episode_id.in_(ids), Report.is_active.is_(True)).group_by(Report.episode_id))).all()
        total_counts = {i: n for i, n, _ in counted}
        work_counts = {i: int(w) for i, _, w in counted}
        stmt = _loaded(select(Report).where(Report.episode_id.in_(ids), _visible(principal)).order_by(Report.event_datetime, Report.id))
        for r in (await db.execute(stmt)).scalars():
            reports[r.episode_id].append(r)
    parts = await _participants(db, [r.id for rs in reports.values() for r in rs]) if with_reports else {}
    out = []
    for ep in episodes:
        e, g = eq[ep.equipment_id], gr[ep.group_id]
        visible = reports[ep.id]
        item = {"id": ep.id, "equipment": {"id": e.id, "code": e.equipment_code},
                "group": {"id": g.id, "code": g.code, "name": g.name},
                "started_at": ep.started_at, "ended_at": ep.ended_at, "is_open": ep.ended_at is None,
                "start_entered_at_restore": ep.start_entered_at_restore, "stats_cutoff": cutoff,
                "can_edit_causes": episode_causes.may_edit(principal, ep, e),
                "cause_group_id": episode_causes.option_group(ep, e.group_id),
                "causes": chips.get((ep.id, episode_tags.CAUSE), []), "actions": chips.get((ep.id, episode_tags.ACTION), []),
                **_figures(ep, hours, now, cutoff)}
        if with_reports:
            overlaps = _overlaps(principal, visible) if with_marks else {r.id: None for r in visible}
            rows = [{**_item(principal, r, parts[r.id]), "episode_role": r.episode_role, "overlaps_with": overlaps[r.id]}
                    for r in visible]
            # By the ANSWERED time: the stored order would place a colleague's request between two work sessions.
            rows.sort(key=lambda x: (_utc(x["event_datetime"]), x["id"]))
            # A material request carries no work: it neither hides nor adds person-minutes.
            work = [x for x in rows if x["episode_role"] != REQUEST]
            full = all(can_see_all_labor(principal, r.group_id, r.created_by) for r in visible if r.episode_role != REQUEST)
            complete = len(visible) == total_counts.get(ep.id, 0)
            work_complete = len(work) == work_counts.get(ep.id, 0)
            item.update(reports=rows, reports_complete=complete,
                        # the viewer's OWN minutes only (his footnote), taken from his own participant rows: a restricted row carries none
                        my_minutes_total=sum(p.minutes for r in visible for p in parts[r.id] if p.user_id == principal.user_id),
                        person_minutes_total=sum(x["total_minutes"] for x in work) if work_complete and full else None)
        out.append(item)
    return out


async def episode_summary(db: AsyncSession, principal: Principal, episode_id: int) -> dict:
    ep = (await db.execute(select(FailureEpisode).where(FailureEpisode.id == episode_id, _episode_visible(principal)))).scalar_one_or_none()
    if ep is None:
        raise DomainError("episode_not_found", 404)  # same answer for missing and not-yours
    return (await _episodes_with_context(db, principal, [ep], with_reports=True))[0]


async def episode_requests(db: AsyncSession, principal: Principal, episode_id: int) -> list[dict]:
    """Every material request of one stop that the viewer may see, with its lines: what a would-be requester checks first."""
    ep = (await db.execute(select(FailureEpisode.id).where(FailureEpisode.id == episode_id, _episode_visible(principal)))).scalar_one_or_none()
    if ep is None:
        raise DomainError("episode_not_found", 404)
    stmt = _loaded(select(Report).where(Report.episode_id == ep, Report.episode_role == REQUEST, Report.is_active.is_(True),
                                        _visible(principal)).order_by(Report.id))
    rows = list((await db.execute(stmt)).scalars())
    lines = await report_parts.read_lines(db, [r.id for r in rows])
    return [{"id": r.id, "report_number": r.report_number, "followup_done": r.followup_done_at is not None,
             "creator": {"id": r.creator.id, "full_name": r.creator.full_name}, "part_lines": lines[r.id]} for r in rows]


async def stopped_list(db: AsyncSession, principal: Principal, limit: int = MAX_STOPPED) -> list[dict]:
    """Open episodes the viewer may see, the oldest first."""
    eps = list((await db.execute(select(FailureEpisode).where(FailureEpisode.ended_at.is_(None), _episode_visible(principal))
                                 .order_by(FailureEpisode.started_at, FailureEpisode.id).limit(min(limit, MAX_STOPPED)))).scalars())
    # The list shows no overlap marks: do not compare the report pairs of every stopped episode for nothing.
    full = await _episodes_with_context(db, principal, eps, with_reports=True, with_marks=False)
    out = []
    for f in full:
        opener = next((r for r in f["reports"] if r["episode_role"] == "OPEN"), None)
        out.append({k: f[k] for k in ("id", "equipment", "group", "started_at", "start_entered_at_restore", "downtime_so_far_minutes",
                                      "counted_downtime_minutes", "causes", "stats_cutoff", "operating_day_minutes")}
                   | {"opening_report": {"id": opener["id"], "report_number": opener["report_number"]} if opener else None})
    return out


async def equipment_state(db: AsyncSession, principal: Principal, equipment_id: int) -> dict:
    row = (await db.execute(apply_equipment_scope(select(Equipment).where(Equipment.id == equipment_id), principal))).scalar_one_or_none()
    if row is None:
        raise DomainError("equipment_not_found", 404)
    # Closed history FIRST, visibility applied in SQL BEFORE the limit (review F-01: a limit before the filter could hide five
    # older visible episodes behind newer invisible ones). Open detection is a separate read that ignores visibility, so a
    # hidden open episode still makes the equipment «STOPPED». Reading closed first means one episode can never appear in both
    # (a closed episode is not reopened, so an episode seen open in the second read was open in the first as well).
    closed = list((await db.execute(select(FailureEpisode).where(FailureEpisode.equipment_id == row.id, FailureEpisode.ended_at.is_not(None),
                                                                 _episode_visible(principal))
                                    .order_by(FailureEpisode.started_at.desc(), FailureEpisode.id.desc()).limit(RECENT_CLOSED))).scalars())
    open_any = (await db.execute(select(FailureEpisode).where(FailureEpisode.equipment_id == row.id, FailureEpisode.ended_at.is_(None)))).scalar_one_or_none()
    # Both counts use the same visibility as the lists they head, so a number never reveals a hidden report or episode.
    report_count = (await db.execute(select(func.count()).select_from(Report).where(Report.equipment_id == row.id, _visible(principal)))).scalar_one()
    closed_count = (await db.execute(select(func.count()).select_from(FailureEpisode).where(
        FailureEpisode.equipment_id == row.id, FailureEpisode.ended_at.is_not(None), _episode_visible(principal)))).scalar_one()
    scope = principal.scope(C.REPORT_VIEW)
    can = lambda e: scope is Scope.ALL or (scope is Scope.GROUPS and e.group_id in principal.group_ids)  # noqa: E731
    opened = (await _episodes_with_context(db, principal, [open_any], with_reports=True))[0] if open_any and can(open_any) else None
    recent = await _episodes_with_context(db, principal, closed, with_reports=False) if closed else []
    for r in recent:
        r.update(reports=None, reports_complete=None, my_minutes_total=None, person_minutes_total=None)
    state = "STOPPED" if open_any is not None else "OK"
    return {"equipment": {"id": row.id, "code": row.equipment_code}, "state": state,
            "open_episode": opened, "recent_closed": recent,
            "report_count": report_count, "closed_count": closed_count}
