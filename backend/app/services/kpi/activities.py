"""Activities: report counts by kind, repair sessions and the equipment with the most requested part lines.

Scope and date: every figure takes the report's FROZEN group and its `event_datetime` (the day of the work; for a
material request or a topic the server's own date). Deleted reports never count.
"""
from collections import Counter
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.permissions import Principal
from app.models import Equipment, Group, Report, ReportType
from app.models.parts import ReportPart
from app.services.kpi import registry
from app.services.kpi.scope import group_filter, in_groups, session_conditions, utc
from app.services.kpi.window import Window, bucket_key, buckets, make_window

KIND_KEYS = {"FAILURE": "failure", "MONITORING": "monitoring", "TOPIC": "topic", "MATERIAL_REQUEST": "material_request"}
COUNT_FIELDS = (*KIND_KEYS.values(), "other")


def in_window(window: Window) -> tuple:
    return Report.is_active.is_(True), Report.event_datetime >= window.start, Report.event_datetime < window.end


def kind_counts(kinds) -> dict:
    """`kinds` are the `report_types.kind` values of the reports; a manager-created (old) type has none."""
    counts = Counter(KIND_KEYS.get(k, "other") for k in kinds)
    return {**{f: counts[f] for f in COUNT_FIELDS}, "total": sum(counts.values())}


async def groups_of(db: AsyncSession, groups: list[int] | None, with_data: set[int]) -> list[dict]:
    """The rows of a per-group figure: every active group in scope, and an inactive one only if it has something."""
    rows = (await db.execute(select(Group.id, Group.code, Group.name, Group.is_active)
                             .where(in_groups(Group.id, groups)).order_by(Group.code))).all()
    return [{"id": i, "code": code, "name": name} for i, code, name, active in rows if active or i in with_data]


async def top_requested_parts(db: AsyncSession, groups: list[int] | None, window: Window, limit: int) -> list[dict]:
    """Part LINES of material requests that name an equipment, «سایر» lines included."""
    lines = func.count(ReportPart.id)
    rows = (await db.execute(
        select(Equipment.id, Equipment.equipment_code, lines)
        .select_from(ReportPart).join(Report, Report.id == ReportPart.report_id)
        .join(ReportType, ReportType.id == Report.report_type_id).join(Equipment, Equipment.id == Report.equipment_id)
        .where(ReportType.kind == "MATERIAL_REQUEST", in_groups(Report.group_id, groups), *in_window(window))
        .group_by(Equipment.id, Equipment.equipment_code)
        .order_by(lines.desc(), Equipment.equipment_code).limit(limit))).all()
    return [{"equipment": {"id": i, "code": code}, "lines": n} for i, code, n in rows]


async def activities(db: AsyncSession, principal: Principal, date_from: date, date_to: date,
                     group_id: int | None = None, period: str = "month", top: int = 3) -> dict:
    registry.require(principal, "report_counts", "repair_sessions", "requested_parts")
    window = make_window(date_from, date_to)
    groups = await group_filter(db, principal, group_id)
    spans = buckets(date_from, date_to, period)
    where = (in_groups(Report.group_id, groups), *in_window(window))
    reports = (await db.execute(select(Report.group_id, ReportType.kind, Report.event_datetime)
                                .join(ReportType, ReportType.id == Report.report_type_id).where(*where))).all()
    sessions = (await db.execute(select(Report.group_id, Report.event_datetime)
                                 .where(*where, *session_conditions()))).all()
    by_bucket: dict[str, list] = {b.key: [] for b in spans}
    for _, kind, moment in reports:
        by_bucket[bucket_key(utc(moment), spans)].append(kind)
    session_buckets = Counter(bucket_key(utc(moment), spans) for _, moment in sessions)
    session_groups = Counter(g for g, _ in sessions)
    named = await groups_of(db, groups, {r[0] for r in reports})
    return {
        "reports": {**kind_counts(r[1] for r in reports),
                    "series": [{"key": b.key, **kind_counts(by_bucket[b.key])} for b in spans],
                    "by_group": [{"group": g, **kind_counts(r[1] for r in reports if r[0] == g["id"])} for g in named]},
        "repair_sessions": {"total": len(sessions),
                            "series": [{"key": b.key, "count": session_buckets[b.key]} for b in spans],
                            "by_group": [{"group": g, "count": session_groups[g["id"]]} for g in named]},
        "requested_parts": await top_requested_parts(db, groups, window, top),
    }


async def own_report_counts(db: AsyncSession, user_id: int, window: Window) -> dict:
    """The reports a person CREATED, whatever the group (a creator always sees his own)."""
    rows = (await db.execute(select(ReportType.kind).select_from(Report)
                             .join(ReportType, ReportType.id == Report.report_type_id)
                             .where(Report.created_by == user_id, *in_window(window)))).scalars().all()
    return kind_counts(rows)
