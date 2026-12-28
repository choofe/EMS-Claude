"""A material request composed inside its base report and filed with it (redesign-request-atomic).

One transaction, both reports or neither. The request takes the base report's equipment, group, stop and server time; the
caller has locked the equipment, and the base row is its own uncommitted insert, so no source lock is needed. Which base
reports may carry one is the same rule as the «request part» button (`report_links.eligible`); a failure report that
passes it has a stop that is still open. Locks: the request's type right after the base type, its part lines together with
the base's (`report_parts.plan_lines`)."""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DomainError
from app.models import Report, ReportPart, ReportType
from app.services import failure_episodes, report_links
from app.services.audit import add_audit


async def lock_type(db: AsyncSession) -> ReportType:
    rtype = (await db.execute(select(ReportType).where(ReportType.kind == report_links.REQUEST_KIND)
                              .with_for_update(read=True))).scalar_one_or_none()
    if rtype is None:
        raise DomainError("report_type_not_found", 404)
    if not rtype.is_active:
        raise DomainError("report_type_inactive", 409)
    return rtype


async def file(db: AsyncSession, *, base: Report, base_kind: str | None, rtype: ReportType, description: str,
               lines: list[dict], report_number: str, stop_id: int | None) -> Report:
    """`base` is flushed; `stop_id` is the stop the request joins (the base's, or the running one for a topic)."""
    if not report_links.eligible(base_kind, base):
        raise DomainError("source_not_eligible", 422)
    request = Report(
        report_number=report_number, equipment_id=base.equipment_id, group_id=base.group_id, report_type_id=rtype.id,
        is_general=rtype.equipment_mode != "REQUIRED", event_datetime=base.created_at, ended_at=None, time_unknown=False,
        report_jalali_year=base.report_jalali_year, created_by=base.created_by, description=description,
        created_at=base.created_at, client_request_id=None, episode_id=stop_id,
        episode_role=failure_episodes.REQUEST if stop_id else None, followup_requested=True, source_report_id=base.id,
    )
    db.add(request)
    await db.flush()
    for line in lines:
        db.add(ReportPart(report_id=request.id, **line))
    add_audit(db, actor_id=base.created_by, action="report.create", entity_type="report", entity_id=request.id,
              metadata={"report_number": report_number, "equipment_id": base.equipment_id, "group_id": base.group_id,
                        "report_type_id": rtype.id, "part_line_count": len(lines), "episode_id": stop_id,
                        "episode_role": request.episode_role, "source_report_id": base.id, "with_source": True})
    return request


async def filed_with(db: AsyncSession, base: Report) -> dict | None:
    """The request stored by the same submission as `base` (for a retry's answer). Both carry one creation instant;
    a request made later from the button does not."""
    row = (await db.execute(select(Report.id, Report.report_number)
                            .where(Report.source_report_id == base.id, Report.created_at == base.created_at))).first()
    return {"id": row.id, "report_number": row.report_number} if row else None
