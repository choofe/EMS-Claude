"""Failure episodes: read and MANAGEMENT-only corrections (redesign-corrections). No screen uses these yet; see
`app/services/episode_corrections.py` for the rules."""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_capability
from app.core.permissions import Capability as C, Principal
from app.db.session import get_db
from app.schemas.episodes import EpisodeCorrection, EpisodeOut
from app.services import episode_corrections

router = APIRouter(prefix="/failure-episodes", tags=["failure-episodes"])
_correct = require_capability(C.FAILURE_EPISODES_CORRECT)


@router.get("/{episode_id}", response_model=EpisodeOut)
async def read_episode(episode_id: int, _: Principal = Depends(_correct), db: AsyncSession = Depends(get_db)) -> dict:
    return await episode_corrections.read_episode(db, episode_id)


@router.post("/{episode_id}/corrections", response_model=EpisodeOut)
async def correct_episode(episode_id: int, body: EpisodeCorrection, actor: Principal = Depends(_correct),
                          db: AsyncSession = Depends(get_db)) -> dict:
    return await episode_corrections.correct_episode(db, actor_id=actor.user_id, episode_id=episode_id, body=body)
