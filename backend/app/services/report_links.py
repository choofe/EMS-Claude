"""A material request made FROM another report (redesign-request-link).

The source is a TOPIC report, or a FAILURE work report (OPEN or SESSION) while THAT stop is still open. The request takes the
source's group and equipment, also after the equipment moved to another group: the right to file it follows the source's
frozen group. The link is written once, at creation, and both sides are always of one group (a database constraint).

Lock order inside report creation: equipment -> report type -> group (general source only) -> SOURCE (FOR SHARE) -> draft.
The equipment lock keeps the source's stop from being closed or corrected before the request commits."""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DomainError
from app.core.permissions import Capability, Principal, Scope
from app.models import Equipment, Group, Report, ReportType, User
from app.models.failure_episode import FailureEpisode
from app.services import report_parts

REQUEST_KIND = "MATERIAL_REQUEST"
SERVER_DATED_KINDS = (REQUEST_KIND, "TOPIC")  # the client's times are ignored; a colleague sees the day only


def _may_file_in(principal: Principal, group_id: int) -> bool:
    scope = principal.scope(Capability.REPORT_CREATE)
    return scope is Scope.ALL or (scope is Scope.GROUPS and group_id in principal.group_ids)


def eligible(kind: str | None, source: Report) -> bool:
    """By what the source IS (never changes); whether its stop is still open is checked apart."""
    if kind == "TOPIC":
        return True
    # a stop notice has no end: it records no work
    return kind == "FAILURE" and source.episode_role in ("OPEN", "SESSION") and source.ended_at is not None


async def _stop_is_open(db: AsyncSession, episode_id: int) -> bool:
    ended = select(FailureEpisode.ended_at).where(FailureEpisode.id == episode_id)
    return (await db.execute(ended)).scalar_one() is None


async def locate(db: AsyncSession, principal: Principal, source_id: int) -> tuple[int | None, int]:
    """`(equipment_id, group_id)` of the source, read before any lock (neither changes today). Not yours == missing."""
    row = (await db.execute(select(Report.equipment_id, Report.group_id)
                            .where(Report.id == source_id, Report.is_active.is_(True)))).first()
    if row is None or not _may_file_in(principal, row.group_id):
        raise DomainError("source_report_not_found", 404)
    return row.equipment_id, row.group_id


async def lock_source(db: AsyncSession, source_id: int, *, equipment_id: int | None) -> tuple[Report, int | None]:
    """The locked source and the stop the request must join (None: a topic, which follows the ordinary rule)."""
    found = (await db.execute(select(Report, ReportType.kind).join(ReportType, ReportType.id == Report.report_type_id)
                              .where(Report.id == source_id, Report.is_active.is_(True))
                              .with_for_update(read=True, of=Report).execution_options(populate_existing=True))).first()
    if found is None or found[0].equipment_id != equipment_id:  # deleted or moved while we waited
        raise DomainError("source_report_not_found", 404)
    source, kind = found
    if not eligible(kind, source):
        raise DomainError("source_not_eligible", 422)
    if kind != "FAILURE":
        return source, None
    if not await _stop_is_open(db, source.episode_id):
        raise DomainError("source_stop_closed", 409)
    return source, source.episode_id


async def can_request(db: AsyncSession, principal: Principal, report: Report) -> bool:
    """Whether to offer «request part» on this (already visible) report. Creation checks everything again."""
    if not _may_file_in(principal, report.group_id) or not eligible(report.report_type.kind, report):
        return False
    if report.report_type.kind == "FAILURE" and not await _stop_is_open(db, report.episode_id):
        return False
    if report.equipment_id is not None:
        equipment = select(Equipment.is_active).where(Equipment.id == report.equipment_id)
        if not (await db.execute(equipment)).scalar_one():
            return False
    group = select(Group.is_active).where(Group.id == report.group_id)
    request_type = select(ReportType.is_active).where(ReportType.kind == REQUEST_KIND)
    return bool((await db.execute(group)).scalar_one() and (await db.execute(request_type)).scalar_one_or_none())


async def read_links(db: AsyncSession, report: Report, visible) -> dict:
    """Both directions, only reports the viewer may see (`visible` = his report scope)."""
    from app.services.report_time import day_mark  # report_time imports REQUEST_KIND from here
    source = None
    if report.source_report_id is not None:
        row = (await db.execute(select(Report.id, Report.report_number)
                                .where(Report.id == report.source_report_id, visible))).first()
        source = {"id": row.id, "report_number": row.report_number} if row else None
    rows = (await db.execute(
        select(Report.id, Report.report_number, Report.followup_done_at, Report.event_datetime,
               User.id.label("creator_id"), User.full_name)
        .join(User, User.id == Report.created_by)
        .where(Report.source_report_id == report.id, visible).order_by(Report.id))).all()
    lines = await report_parts.read_lines(db, [r.id for r in rows])
    return {"source": source, "requests": [{
        "id": r.id, "report_number": r.report_number, "followup_done": r.followup_done_at is not None,
        "creator": {"id": r.creator_id, "full_name": r.full_name},
        "event_datetime": day_mark(r.event_datetime),  # no viewer needs more than the day here
        "part_lines": lines[r.id]} for r in rows]}
