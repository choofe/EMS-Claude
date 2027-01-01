"""Work hours in person-minutes: total, per group and per person (dashboard), and a person's own (panel).

The minutes belong to the FROZEN group of the report, also a helper's from another group, and to the Tehran day on which
the report's work started (a night session is not split). Failure, monitoring and other are always given apart, so a
total never hides monitoring inside repair time.

Own panel: for a group the caller is not a member of, only group, equipment code, report type and his minutes leave the
server (no report number, people, description, count or date on those rows). The time series gives his member and
non-member minutes as numbers only: the dates of his own work follow from the chosen range anyway.
"""
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DomainError
from app.core.permissions import Capability as C, Principal, Scope
from app.models import Equipment, Group, Report, ReportParticipant, ReportType, User
from app.services.kpi import registry
from app.services.kpi.activities import groups_of, in_window, own_report_counts
from app.services.kpi.scope import group_filter, in_groups, utc
from app.services.kpi.window import Window, bucket_key, buckets, make_window

OWN_MAX_DAYS = 60  # the panel of a USER
HOUR_KEYS = {"FAILURE": "failure", "MONITORING": "monitoring"}


def split(rows) -> dict:
    """`rows` have `.kind` and `.minutes`."""
    out = {"failure": 0, "monitoring": 0, "other": 0}
    for r in rows:
        out[HOUR_KEYS.get(r.kind, "other")] += r.minutes
    return {**out, "total": sum(out.values())}


def _by_bucket(rows, spans) -> dict[str, list]:
    out: dict[str, list] = {b.key: [] for b in spans}
    for r in rows:
        out[bucket_key(utc(r.event_datetime), spans)].append(r)
    return out


def _series(rows, spans) -> list[dict]:
    return [{"key": key, **split(own)} for key, own in _by_bucket(rows, spans).items()]


def membership(rows, group_ids) -> dict:
    """Own minutes in groups the caller is a member of now, in the others, and together."""
    mine = sum(r.minutes for r in rows if r.group_id in group_ids)
    total = sum(r.minutes for r in rows)
    return {"member_minutes": mine, "non_member_minutes": total - mine, "total_minutes": total}


async def _rows(db: AsyncSession, window: Window, *where) -> list:
    return (await db.execute(
        select(Report.group_id, ReportType.kind, Report.event_datetime, ReportParticipant.minutes,
               ReportParticipant.user_id, Report.equipment_id, Report.report_type_id)
        .select_from(ReportParticipant).join(Report, Report.id == ReportParticipant.report_id)
        .join(ReportType, ReportType.id == Report.report_type_id)
        .where(*in_window(window), *where))).all()


async def labor_hours(db: AsyncSession, principal: Principal, date_from: date, date_to: date,
                      group_id: int | None = None, period: str = "month") -> dict:
    registry.require(principal, "labor_hours")
    window = make_window(date_from, date_to)
    groups = await group_filter(db, principal, group_id)
    rows = await _rows(db, window, in_groups(Report.group_id, groups))
    people: dict[int, list] = {}
    for r in rows:
        people.setdefault(r.user_id, []).append(r)
    names = dict((await db.execute(select(User.id, User.full_name).where(User.id.in_(list(people))))).all()) if people else {}
    ranked = [{"user": {"id": i, "full_name": names[i]}, **split(own)} for i, own in people.items()]
    ranked.sort(key=lambda p: (-p["total"], p["user"]["full_name"], p["user"]["id"]))
    named = await groups_of(db, groups, {r.group_id for r in rows})
    return {**split(rows), "series": _series(rows, buckets(date_from, date_to, period)),
            "by_group": [{"group": g, **split(r for r in rows if r.group_id == g["id"])} for g in named],
            "people": ranked}


async def _other_group_rows(db: AsyncSession, rows: list) -> list[dict]:
    minutes: dict[tuple, int] = {}
    for r in rows:
        key = (r.group_id, r.equipment_id, r.report_type_id)
        minutes[key] = minutes.get(key, 0) + r.minutes
    if not minutes:
        return []

    async def names(model, column, ids) -> dict:
        return dict((await db.execute(select(model.id, column).where(model.id.in_(list(ids))))).all())

    group_names = await names(Group, Group.name, {k[0] for k in minutes})
    codes = await names(Equipment, Equipment.equipment_code, {k[1] for k in minutes if k[1] is not None})
    types = await names(ReportType, ReportType.name_fa, {k[2] for k in minutes})
    out = [{"group_name": group_names[g], "equipment_code": codes.get(e), "report_type": types[t], "minutes": n}
           for (g, e, t), n in minutes.items()]
    return sorted(out, key=lambda x: (x["group_name"], x["equipment_code"] or "", x["report_type"]))


async def my_labor(db: AsyncSession, principal: Principal, date_from: date, date_to: date, period: str = "day") -> dict:
    """Own minutes only, filtered by the caller's id in the query; there is no parameter that names a person."""
    registry.require(principal, "my_hours", "my_reports")
    window = make_window(date_from, date_to)
    if principal.scope(C.REPORT_ANALYTICS) is Scope.OWN and (date_to - date_from).days >= OWN_MAX_DAYS:
        raise DomainError("date_range_too_long", 422, max_days=OWN_MAX_DAYS)
    rows = await _rows(db, window, ReportParticipant.user_id == principal.user_id)
    others = [r for r in rows if r.group_id not in principal.group_ids]  # membership as of now
    spans = buckets(date_from, date_to, period)
    return {**membership(rows, principal.group_ids), "by_kind": split(rows),
            "series": [{"key": key, **membership(own, principal.group_ids)}
                       for key, own in _by_bucket(rows, spans).items()],
            "non_member": await _other_group_rows(db, others),
            "my_reports": await own_report_counts(db, principal.user_id, window)}
