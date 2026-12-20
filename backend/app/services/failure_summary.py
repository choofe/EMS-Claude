"""Derived failure summary (redesign-failure-summary): the stopped-equipment list, one episode in full, and the failure
state of one equipment. NOTHING is copied or stored; every figure is computed from the episode and its reports.

Visibility (decided in the query, never by the UI; Handoff, Section 3 «Failure summary»):
  * An episode is visible like a report: `report.view` scope against `failure_episodes.group_id` (the frozen group).
  * The reports listed under an episode are filtered by the SAME rule as the reports list (`report_views._visible`).
  * Labor: exactly `report_views._item` (`can_see_all_labor`): a viewer gets `total_minutes`/`people_count` of a report only
    where the reports list would give them, and always his own row. `person_minutes_total` exists only when EVERY report
    of the episode is visible AND fully labor-visible to the viewer; otherwise `None` (a partial sum would mislead and
    would leak the size of hidden work). A USER therefore sees only `my_minutes_total` of reports he is part of.
  * No mobile numbers, no participant names: the summary carries no participant rows at all.

Open episodes (Supervisor, 2026-12-20): the list and the equipment page show the stop «until now»
(`downtime_so_far_minutes`); statistics may use only `counted_downtime_minutes`, which stops at the end of the previous
Tehran day, because a report written today may still close the episode. An episode that began today counts 0.
"""
from datetime import datetime, time, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DomainError
from app.core.jalali import BUSINESS_TZ, to_business_time
from app.core.permissions import Capability as C, Principal, Scope
from app.core.scoping import apply_equipment_scope
from app.core.security import utcnow
from app.models import Equipment, Group, Report
from app.models.episode_lists import EpisodeTag, FailureType, RestoreAction
from app.models.failure_episode import FailureEpisode
from app.services import episode_tags
from app.services.downtime import downtime_minutes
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


async def _chips(db: AsyncSession, episode_ids: list[int]) -> dict[tuple[int, str], list[dict]]:
    out: dict[tuple[int, str], list[dict]] = {}
    if not episode_ids:
        return out
    for kind, model, column in ((episode_tags.CAUSE, FailureType, EpisodeTag.failure_type_id),
                                (episode_tags.ACTION, RestoreAction, EpisodeTag.restore_action_id)):
        rows = (await db.execute(select(EpisodeTag.episode_id, column, EpisodeTag.other_text, model.name)
                                 .outerjoin(model, model.id == column)
                                 .where(EpisodeTag.episode_id.in_(episode_ids), EpisodeTag.kind == kind)
                                 .order_by(EpisodeTag.episode_id, EpisodeTag.position))).all()
        for eid, item_id, text, name in rows:
            out.setdefault((eid, kind), []).append({"item_id": item_id, "name": name, "text": text})
    return out


def _figures(ep: FailureEpisode, hours: OperatingHours, now: datetime, cutoff: datetime) -> dict:
    if ep.ended_at is not None:
        whole = downtime_minutes(ep.started_at, ep.ended_at, hours)
        return {"downtime_minutes": whole, "downtime_so_far_minutes": None, "counted_downtime_minutes": whole}
    so_far = downtime_minutes(ep.started_at, now, hours)
    return {"downtime_minutes": so_far, "downtime_so_far_minutes": so_far,
            "counted_downtime_minutes": downtime_minutes(ep.started_at, cutoff, hours)}


async def _episodes_with_context(db: AsyncSession, principal: Principal, episodes: list[FailureEpisode], *,
                                 with_reports: bool) -> list[dict]:
    hours, now = await get_operating_hours(db), utcnow()
    cutoff = stats_cutoff(now)
    chips = await _chips(db, [e.id for e in episodes])
    eq = {e.id: e for e in (await db.execute(select(Equipment).where(Equipment.id.in_({x.equipment_id for x in episodes})))).scalars()} if episodes else {}
    gr = {g.id: g for g in (await db.execute(select(Group).where(Group.id.in_({x.group_id for x in episodes})))).scalars()} if episodes else {}
    reports: dict[int, list[Report]] = {e.id: [] for e in episodes}
    total_counts: dict[int, int] = {}
    if episodes:
        ids = [e.id for e in episodes]
        total_counts = dict((await db.execute(select(Report.episode_id, func.count()).where(Report.episode_id.in_(ids), Report.is_active.is_(True))
                                               .group_by(Report.episode_id))).all())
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
                "causes": chips.get((ep.id, episode_tags.CAUSE), []), "actions": chips.get((ep.id, episode_tags.ACTION), []),
                **_figures(ep, hours, now, cutoff)}
        if with_reports:
            rows = [{**_item(principal, r, parts[r.id]), "episode_role": r.episode_role} for r in visible]
            full = all(can_see_all_labor(principal, r.group_id, r.created_by) for r in visible)
            complete = len(visible) == total_counts.get(ep.id, 0)
            item.update(reports=rows, reports_complete=complete,
                        my_minutes_total=sum(x["my_minutes"] or 0 for x in rows),
                        person_minutes_total=sum(x["total_minutes"] for x in rows) if complete and full else None)
        out.append(item)
    return out


async def episode_summary(db: AsyncSession, principal: Principal, episode_id: int) -> dict:
    ep = (await db.execute(select(FailureEpisode).where(FailureEpisode.id == episode_id, _episode_visible(principal)))).scalar_one_or_none()
    if ep is None:
        raise DomainError("episode_not_found", 404)  # same answer for missing and not-yours
    return (await _episodes_with_context(db, principal, [ep], with_reports=True))[0]


async def stopped_list(db: AsyncSession, principal: Principal, limit: int = MAX_STOPPED) -> list[dict]:
    """Open episodes the viewer may see, the oldest first."""
    eps = list((await db.execute(select(FailureEpisode).where(FailureEpisode.ended_at.is_(None), _episode_visible(principal))
                                 .order_by(FailureEpisode.started_at, FailureEpisode.id).limit(min(limit, MAX_STOPPED)))).scalars())
    full = await _episodes_with_context(db, principal, eps, with_reports=True)
    out = []
    for f in full:
        opener = next((r for r in f["reports"] if r["episode_role"] == "OPEN"), None)
        out.append({k: f[k] for k in ("id", "equipment", "group", "started_at", "start_entered_at_restore", "downtime_so_far_minutes",
                                      "counted_downtime_minutes", "causes", "stats_cutoff")}
                   | {"opening_report": {"id": opener["id"], "report_number": opener["report_number"]} if opener else None})
    return out


async def equipment_state(db: AsyncSession, principal: Principal, equipment_id: int) -> dict:
    row = (await db.execute(apply_equipment_scope(select(Equipment).where(Equipment.id == equipment_id), principal))).scalar_one_or_none()
    if row is None:
        raise DomainError("equipment_not_found", 404)
    base = select(FailureEpisode).where(FailureEpisode.equipment_id == row.id, _episode_visible(principal))
    open_ep = (await db.execute(base.where(FailureEpisode.ended_at.is_(None)))).scalar_one_or_none()
    closed = list((await db.execute(base.where(FailureEpisode.ended_at.is_not(None))
                                    .order_by(FailureEpisode.started_at.desc(), FailureEpisode.id.desc()).limit(RECENT_CLOSED))).scalars())
    opened = (await _episodes_with_context(db, principal, [open_ep], with_reports=True))[0] if open_ep else None
    recent = await _episodes_with_context(db, principal, closed, with_reports=False) if closed else []
    for r in recent:
        r.update(reports=[], reports_complete=False, my_minutes_total=0, person_minutes_total=None)
    return {"equipment": {"id": row.id, "code": row.equipment_code}, "state": "STOPPED" if opened else "OK",
            "open_episode": opened, "recent_closed": recent}
