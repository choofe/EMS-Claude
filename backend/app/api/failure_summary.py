"""Failure summary reads (redesign-failure-summary): stopped-equipment list, one episode, one equipment's failure state.
Every role with `report.view` may call them; what comes back is decided in `app/services/failure_summary.py`."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_capability
from app.core.permissions import Capability as C, Principal
from app.db.session import get_db
from app.schemas.failure_summary import EpisodeRequest, EpisodeSummary, EquipmentFailureState, StoppedItem
from app.services import failure_summary

router = APIRouter(prefix="/failure-summary", tags=["failure-summary"])
_view = require_capability(C.REPORT_VIEW)


@router.get("/stopped", response_model=list[StoppedItem])
async def stopped(limit: int = Query(100, ge=1, le=200), principal: Principal = Depends(_view), db: AsyncSession = Depends(get_db)) -> list[dict]:
    return await failure_summary.stopped_list(db, principal, limit)


@router.get("/episodes/{episode_id}", response_model=EpisodeSummary)
async def episode(episode_id: int, principal: Principal = Depends(_view), db: AsyncSession = Depends(get_db)) -> dict:
    return await failure_summary.episode_summary(db, principal, episode_id)


@router.get("/episodes/{episode_id}/requests", response_model=list[EpisodeRequest])
async def episode_requests(episode_id: int, principal: Principal = Depends(_view), db: AsyncSession = Depends(get_db)) -> list[dict]:
    return await failure_summary.episode_requests(db, principal, episode_id)


@router.get("/equipment/{equipment_id}", response_model=EquipmentFailureState)
async def equipment(equipment_id: int, principal: Principal = Depends(_view), db: AsyncSession = Depends(get_db)) -> dict:
    return await failure_summary.equipment_state(db, principal, equipment_id)
