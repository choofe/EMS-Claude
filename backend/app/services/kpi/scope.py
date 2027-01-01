"""Who counts what: the group scope of the dashboard and the definition of a work session, shared by all metrics."""
from datetime import datetime, timezone

from sqlalchemy import exists, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DomainError
from app.core.permissions import Capability as C, Principal, Scope
from app.models import Group, Report, ReportParticipant
from app.services.failure_episodes import REQUEST
from app.services.kpi import registry


async def group_filter(db: AsyncSession, principal: Principal, group_id: int | None) -> list[int] | None:
    """The groups to count: None = every group. A group outside the caller's scope answers like a missing one."""
    scope = principal.scope(C.REPORT_ANALYTICS)
    if scope not in registry.DASHBOARD_SCOPES:
        raise DomainError("forbidden", 403)
    if group_id is None:
        return None if scope is Scope.ALL else sorted(principal.group_ids)
    found = (await db.execute(select(Group.id).where(Group.id == group_id))).scalar_one_or_none()
    if found is None or (scope is Scope.GROUPS and group_id not in principal.group_ids):
        raise DomainError("group_not_found", 404)
    return [group_id]


def in_groups(column, groups: list[int] | None):
    return true() if groups is None else column.in_(groups)


def session_conditions() -> tuple:
    """A work session: an active, non-request report of a stop with an end and at least one participant."""
    return (Report.is_active.is_(True), Report.episode_id.is_not(None), Report.episode_role != REQUEST,
            Report.ended_at.is_not(None), exists().where(ReportParticipant.report_id == Report.id))


def utc(dt: datetime | None) -> datetime | None:
    return None if dt is None else (dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc))
