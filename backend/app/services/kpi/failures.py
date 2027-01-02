"""Failure state and failure analysis. One function per metric over rows that are ALREADY scoped.

Scope: stops are filtered in the query by their FROZEN group (`failure_episodes.group_id`); the equipment that forms
the operating time of availability / `MTBF` by its current group (it has no other). Work sessions
(`scope.session_conditions`) of a visible stop are all counted,
also one filed by another group after an equipment move, because the number describes the stop (no hours, no people).
"""
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime
from statistics import mean, median

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import Principal
from app.core.security import utcnow
from app.models import Equipment, Report
from app.models.episode_lists import FailureType
from app.models.failure_episode import FailureEpisode as Ep
from app.services import episode_tags
from app.services.downtime import downtime_minutes
from app.services.failure_summary import stats_cutoff
from app.services.kpi import registry
from app.services.kpi.activities import groups_of
from app.services.kpi.scope import group_filter, in_groups, session_conditions, utc
from app.services.kpi.window import Bucket, Window, buckets, make_window
from app.services.runtime_settings import OperatingHours, get_operating_hours


@dataclass(frozen=True)
class Stop:
    id: int
    equipment_id: int
    code: str
    group_id: int  # frozen on the stop
    equipment_active: bool
    started_at: datetime
    ended_at: datetime | None


def _inside(moment: datetime | None, span: Window | Bucket) -> bool:
    return moment is not None and span.start <= moment < span.end


async def _stops(db: AsyncSession, groups: list[int] | None, *where) -> list[Stop]:
    rows = (await db.execute(select(Ep.id, Ep.equipment_id, Equipment.equipment_code, Ep.group_id, Equipment.is_active,
                                    Ep.started_at, Ep.ended_at)
                             .join(Equipment, Equipment.id == Ep.equipment_id)
                             .where(in_groups(Ep.group_id, groups), *where).order_by(Ep.started_at, Ep.id))).all()
    return [Stop(*r[:5], utc(r[5]), utc(r[6])) for r in rows]


def _touching(window: Window):
    """Stops that have any part, start or end inside the window."""
    return and_(Ep.started_at < window.end, or_(Ep.ended_at.is_(None), Ep.ended_at >= window.start))


async def _session_counts(db: AsyncSession, groups: list[int] | None, window: Window) -> dict[int, int]:
    ids = select(Ep.id).where(in_groups(Ep.group_id, groups), _touching(window))
    rows = (await db.execute(select(Report.episode_id, func.count()).where(
        Report.episode_id.in_(ids), *session_conditions()).group_by(Report.episode_id))).all()
    return dict(rows)


# ------------------------------------------------------------------------------------------------- failure state
def failure_counts(stops: list[Stop], spans: list[Bucket]) -> list[dict]:
    return [{"key": b.key, "count": sum(_inside(s.started_at, b) for s in stops)} for b in spans]


def stop_to_restore(stops: list[Stop], span: Window | Bucket, hours: OperatingHours) -> dict:
    """Closed stops that ENDED in the span, each with its whole downtime (also the part before the span)."""
    values = [downtime_minutes(s.started_at, s.ended_at, hours) for s in stops if _inside(s.ended_at, span)]
    return {"count": len(values), "mean_minutes": round(mean(values)) if values else None,
            "median_minutes": round(median(values)) if values else None}


def reliability(stops: list[Stop], equipment_count: int, span: Window | Bucket, cutoff: datetime,
                hours: OperatingHours) -> dict:
    """Availability and `MTBF` of the ACTIVE equipment, up to the end of the previous Tehran day (an open stop may
    still be closed by a report written today). No operating time or no failure = no figure (a dash), never zero."""
    end = min(span.end, cutoff)
    active = [s for s in stops if s.equipment_active]
    total = equipment_count * downtime_minutes(span.start, end, hours)
    down = sum(downtime_minutes(s.started_at, s.ended_at or end, hours, clip_from=span.start, clip_to=end) for s in active)
    down = min(down, total)  # equipment moved between groups can leave stops without their share of operating time
    failures = sum(span.start <= s.started_at < end for s in active)
    return {"equipment_count": equipment_count, "operating_minutes": total, "downtime_minutes": down, "failures": failures,
            "availability": round((total - down) / total, 4) if total else None,
            "mtbf_minutes": round((total - down) / failures) if total and failures else None}


def group_figures(stops: list[Stop], equipment_count: int, window: Window, cutoff: datetime,
                   hours: OperatingHours) -> dict:
    """One group's row of the comparison chart: the same rules as the totals, over its own stops and equipment."""
    rel = reliability(stops, equipment_count, window, cutoff, hours)
    restore = stop_to_restore(stops, window, hours)
    return {**{x: rel[x] for x in ("equipment_count", "failures", "downtime_minutes", "availability")},
            "failures_per_equipment": round(rel["failures"] / equipment_count, 2) if rel["operating_minutes"] else None,
            "closed_stops": restore["count"], "mean_restore_minutes": restore["mean_minutes"]}


def open_stops(stops: list[Stop], now: datetime, hours: OperatingHours) -> dict:
    """`stops` are the open ones, oldest first."""
    oldest = stops[0] if stops else None
    return {"count": len(stops), "oldest": None if oldest is None else {
        "episode_id": oldest.id, "equipment": {"id": oldest.equipment_id, "code": oldest.code},
        "started_at": oldest.started_at, "age_minutes": max(0, int((now - oldest.started_at).total_seconds() // 60)),
        "downtime_minutes": downtime_minutes(oldest.started_at, now, hours)}}


async def failure_state(db: AsyncSession, principal: Principal, date_from: date, date_to: date,
                        group_id: int | None = None, period: str = "month") -> dict:
    registry.require(principal, "failures", "stop_to_restore", "open_stops", "availability", "mtbf",
                     "failures_per_equipment")
    window = make_window(date_from, date_to)
    groups = await group_filter(db, principal, group_id)
    hours, now = await get_operating_hours(db), utcnow()
    cutoff = stats_cutoff(now)
    stops = await _stops(db, groups, _touching(window))
    counts = dict((await db.execute(select(Equipment.group_id, func.count())
                                    .where(Equipment.is_active.is_(True), in_groups(Equipment.group_id, groups))
                                    .group_by(Equipment.group_id))).all())
    equipment = sum(counts.values())
    named = await groups_of(db, groups, {s.group_id for s in stops})
    months = buckets(date_from, date_to, "month")
    return {
        "failures": {"total": sum(_inside(s.started_at, window) for s in stops),
                     "series": failure_counts(stops, buckets(date_from, date_to, period))},
        "stop_to_restore": {**stop_to_restore(stops, window, hours),
                            "monthly": [{"key": b.key, **stop_to_restore(stops, b, hours)} for b in months]},
        "open_stops": open_stops(await _stops(db, groups, Ep.ended_at.is_(None)), now, hours),
        "reliability": {**reliability(stops, equipment, window, cutoff, hours), "until": min(window.end, cutoff),
                        "monthly": [{"key": b.key, **reliability(stops, equipment, b, cutoff, hours)} for b in months]},
        "by_group": [{"group": g, **group_figures([s for s in stops if s.group_id == g["id"]], counts.get(g["id"], 0),
                                                  window, cutoff, hours)} for g in named],
    }


# ---------------------------------------------------------------------------------------------- failure analysis
def top_equipment(stops: list[Stop], limit: int) -> list[dict]:
    counts = Counter((s.equipment_id, s.code) for s in stops)
    ranked = sorted(counts.items(), key=lambda x: (-x[1], x[0][1]))[:limit]
    return [{"equipment": {"id": i, "code": code}, "stops": n} for (i, code), n in ranked]


async def causes(db: AsyncSession, stops: list[Stop]) -> list[dict]:
    """The MAIN cause of each stop: a list item by id (current name), all «سایر» texts together, or none recorded."""
    chips = await episode_tags.read(db, [s.id for s in stops])
    counts: Counter = Counter()
    names: dict[int, str] = {}
    for s in stops:
        main = next(iter(chips.get((s.id, episode_tags.CAUSE), [])), None)
        if main is None:
            counts[("NONE", None)] += 1
        elif main["item_id"] is None:
            counts[("OTHER", None)] += 1
        else:
            counts[("ITEM", main["item_id"])] += 1
            names[main["item_id"]] = main["name"]
    # Two groups may each have an item of one name: the item's group lets the screen tell them apart.
    owners = dict((await db.execute(select(FailureType.id, FailureType.group_id)
                                    .where(FailureType.id.in_(list(names))))).all()) if names else {}
    ranked = sorted(counts.items(), key=lambda x: (-x[1], x[0][0], x[0][1] or 0))
    return [{"kind": kind, "item_id": item, "name": names.get(item), "group_id": owners.get(item), "stops": n}
            for (kind, item), n in ranked]


def sessions_summary(stops: list[Stop], sessions: dict[int, int], span: Window | Bucket) -> dict:
    """Closed stops that ENDED in the span."""
    values = [sessions.get(s.id, 0) for s in stops if _inside(s.ended_at, span)]
    single = sum(v == 1 for v in values)
    return {"closed_stops": len(values), "mean_sessions": round(mean(values), 2) if values else None,
            "single_session_stops": single, "single_session_share": round(single / len(values), 4) if values else None}


def top_stops(stops: list[Stop], sessions: dict[int, int], limit: int) -> list[dict]:
    ranked = sorted((s for s in stops if sessions.get(s.id)), key=lambda s: (-sessions[s.id], s.started_at, s.id))[:limit]
    return [{"episode_id": s.id, "equipment": {"id": s.equipment_id, "code": s.code}, "started_at": s.started_at,
             "ended_at": s.ended_at, "sessions": sessions[s.id]} for s in ranked]


async def failure_analysis(db: AsyncSession, principal: Principal, date_from: date, date_to: date,
                           group_id: int | None = None, top: int = 5, top_stop: int = 3) -> dict:
    registry.require(principal, "top_equipment", "causes", "sessions_per_stop", "single_session_share", "top_stops")
    window = make_window(date_from, date_to)
    groups = await group_filter(db, principal, group_id)
    stops = await _stops(db, groups, _touching(window))
    started = [s for s in stops if _inside(s.started_at, window)]
    sessions = await _session_counts(db, groups, window)
    return {
        "top_equipment": top_equipment(started, top),
        "causes": await causes(db, started),
        "sessions": {**sessions_summary(stops, sessions, window),
                     "monthly": [{"key": b.key, **sessions_summary(stops, sessions, b)}
                                 for b in buckets(date_from, date_to, "month")]},
        "top_stops": top_stops(started, sessions, top_stop),
    }
