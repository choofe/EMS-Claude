"""Phase 8 statistics. The scope is applied inside the queries (`app/services/kpi`); a USER gets `403` here."""
from datetime import date
from enum import IntEnum
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_capability
from app.core.errors import DomainError
from app.core.permissions import Capability as C, Principal
from app.db.session import get_db
from app.schemas.kpi import FailureAnalysis, FailureState, MetricOut
from app.services.kpi import failures, registry

router = APIRouter(prefix="/kpi", tags=["kpi"])
_view = require_capability(C.REPORT_ANALYTICS)
_MIN, _MAX = date(2000, 1, 1), date(2100, 12, 31)


class Top(IntEnum):  # an enum, not a `Literal`: a query string is text and must convert to the number
    FIVE = 5
    TEN = 10


class TopStopCount(IntEnum):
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
