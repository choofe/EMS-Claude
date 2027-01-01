"""Failure episodes: read and MANAGEMENT-only corrections (redesign-corrections; no screen yet), and cause editing
(kpi-cause-edit). Rules: `app/services/episode_corrections.py` and `app/services/episode_causes.py`."""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_capability
from app.core.permissions import Capability as C, Principal
from app.db.session import get_db
from app.schemas.episodes import CausesChange, CausesOut, EpisodeCorrection, EpisodeOut
from app.services import episode_causes, episode_corrections

router = APIRouter(prefix="/failure-episodes", tags=["failure-episodes"])
_correct = require_capability(C.FAILURE_EPISODES_CORRECT)


@router.get("/{episode_id}", response_model=EpisodeOut)
async def read_episode(episode_id: int, _: Principal = Depends(_correct), db: AsyncSession = Depends(get_db)) -> dict:
    return await episode_corrections.read_episode(db, episode_id)


@router.post("/{episode_id}/corrections", response_model=EpisodeOut)
async def correct_episode(episode_id: int, body: EpisodeCorrection, actor: Principal = Depends(_correct),
                          db: AsyncSession = Depends(get_db)) -> dict:
    return await episode_corrections.correct_episode(db, actor_id=actor.user_id, episode_id=episode_id, body=body)


@router.put("/{episode_id}/causes", response_model=CausesOut)
async def change_causes(episode_id: int, body: CausesChange,
                        actor: Principal = Depends(require_capability(C.REPORT_CREATE)),
                        db: AsyncSession = Depends(get_db)) -> dict:
    return await episode_causes.change_causes(db, actor, episode_id, body)
