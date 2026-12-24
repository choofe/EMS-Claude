"""The follow-up mark «دیده و اقدام شد» (redesign-followup).

Only EXPERT (the report's group) and MANAGEMENT may set or clear it. It is independent of the edit window and the lock,
reversible and audited; done / not done only, no assignee. A report the caller cannot see answers 404 like a missing one.
Setting what is already set changes nothing, so the first marker's name and time stay. The report row is locked."""
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DomainError
from app.core.permissions import Principal
from app.models import Report
from app.services import report_views
from app.services.audit import add_audit


async def set_followup(db: AsyncSession, principal: Principal, report_id: int, done: bool) -> dict:
    report = (await db.execute(select(Report).where(Report.id == report_id, report_views._visible(principal))
                               .with_for_update().execution_options(populate_existing=True))).scalar_one_or_none()
    error = None
    if report is None:
        error = DomainError("report_not_found", 404)
    elif not report_views.can_mark_followup(principal, report.group_id):
        error = DomainError("forbidden", 403)
    elif not report.followup_requested:
        error = DomainError("followup_not_requested", 409)
    if error:
        await db.rollback()  # release the row lock at once
        raise error
    if done != (report.followup_done_at is not None):
        metadata = {"report_number": report.report_number, "group_id": report.group_id}
        if not done:  # keep in the audit who had marked it and when
            metadata |= {"previous_done_by": report.followup_done_by,
                         "previous_done_at": report.followup_done_at.isoformat()}
        report.followup_done_at = datetime.now(timezone.utc) if done else None
        report.followup_done_by = principal.user_id if done else None
        add_audit(db, actor_id=principal.user_id, action="report.followup_done" if done else "report.followup_undone",
                  entity_type="report", entity_id=report.id, metadata=metadata)
    await db.commit()
    return await report_views.get_report(db, principal, report_id)
