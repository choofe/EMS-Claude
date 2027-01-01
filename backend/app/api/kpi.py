"""Phase 8 statistics. The scope is applied inside the queries (`app/services/kpi`); a USER gets `403` on everything but
his own panel (`/labor/me`) and the help texts of its figures."""
from datetime import date
from enum import IntEnum
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_capability
from app.core.errors import DomainError
from app.core.permissions import Capability as C, Principal
from app.db.session import get_db
from app.schemas.kpi import Activities, FailureAnalysis, FailureState, LaborHours, MetricOut, MyLabor
from app.services.kpi import activities, failures, labor, registry

router = APIRouter(prefix="/kpi", tags=["kpi"])
_view = require_capability(C.REPORT_ANALYTICS)
_MIN, _MAX = date(2000, 1, 1), date(2100, 12, 31)


class Top(IntEnum):  # an enum, not a `Literal`: a query string is text and must convert to the number
    FIVE = 5
    TEN = 10


class TopStopCount(IntEnum):  # also the length of the requested-parts list
    THREE = 3
    FIVE = 5


@router.get("/catalog", response_model=list[MetricOut])
async def catalog(principal: Principal = Depends(_view)) -> list:
    metrics = [m for m in registry.METRICS if registry.allowed(principal, m)]
    if not metrics:
        raise DomainError("forbidden", 403)
    return [MetricOut.model_validate(m, from_attributes=True) for m in metrics]


@router.get("/failures/state", response_model=FailureState)
async def state(date_from: date = Query(ge=_MIN, le=_MAX), date_to: date = Query(ge=_MIN, le=_MAX),
                group_id: int | None = None, period: Literal["day", "month", "year"] = "month",
                principal: Principal = Depends(_view), db: AsyncSession = Depends(get_db)) -> dict:
    return await failures.failure_state(db, principal, date_from, date_to, group_id, period)


@router.get("/failures/analysis", response_model=FailureAnalysis)
async def analysis(date_from: date = Query(ge=_MIN, le=_MAX), date_to: date = Query(ge=_MIN, le=_MAX),
                   group_id: int | None = None, top: Top = Top.FIVE, top_stop: TopStopCount = TopStopCount.THREE,
                   principal: Principal = Depends(_view), db: AsyncSession = Depends(get_db)) -> dict:
    return await failures.failure_analysis(db, principal, date_from, date_to, group_id, top, top_stop)


@router.get("/activities", response_model=Activities)
async def activity(date_from: date = Query(ge=_MIN, le=_MAX), date_to: date = Query(ge=_MIN, le=_MAX),
                   group_id: int | None = None, period: Literal["day", "month", "year"] = "month",
                   top: TopStopCount = TopStopCount.THREE,
                   principal: Principal = Depends(_view), db: AsyncSession = Depends(get_db)) -> dict:
    return await activities.activities(db, principal, date_from, date_to, group_id, period, top)


@router.get("/labor", response_model=LaborHours)
async def hours(date_from: date = Query(ge=_MIN, le=_MAX), date_to: date = Query(ge=_MIN, le=_MAX),
                group_id: int | None = None, period: Literal["day", "month", "year"] = "month",
                principal: Principal = Depends(_view), db: AsyncSession = Depends(get_db)) -> dict:
    return await labor.labor_hours(db, principal, date_from, date_to, group_id, period)


@router.get("/labor/me", response_model=MyLabor)
async def my_hours(date_from: date = Query(ge=_MIN, le=_MAX), date_to: date = Query(ge=_MIN, le=_MAX),
                   period: Literal["day", "month", "year"] = "day",
                   principal: Principal = Depends(_view), db: AsyncSession = Depends(get_db)) -> dict:
    return await labor.my_labor(db, principal, date_from, date_to, period)
