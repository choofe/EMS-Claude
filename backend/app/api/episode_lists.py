"""Failure-type and restore-action lists (redesign-lists). Read: every signed-in role (group items only for the
caller's groups). Write: failure types FAILURE_TYPES_EDIT (EXPERT: own groups' items only, checked in the service),
restore actions REPORT_TYPES_MANAGE (MANAGEMENT)."""
from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_capability
from app.core.permissions import Capability as C, Principal
from app.db.session import get_db
from app.schemas.admin import ListItemCreate, ListItemOut, ListItemRename
from app.services import episode_lists

_WRITE = {name: require_capability(cap) for name, cap in episode_lists.WRITE_CAPABILITY.items()}


def _router(list_name: str) -> APIRouter:
    router = APIRouter(prefix=f"/{list_name}", tags=[list_name])
    _manage = _WRITE[list_name]

    @router.get("", response_model=list[ListItemOut])
    async def list_items(group_id: int | None = None, include_inactive: bool = False,
                         principal: Principal = Depends(require_capability(C.REPORT_TYPES_VIEW)),
                         db: AsyncSession = Depends(get_db)) -> list[dict]:
        return await episode_lists.list_items(db, principal, list_name, group_id=group_id, include_inactive=include_inactive)

    @router.post("", response_model=ListItemOut, status_code=201)
    async def create(body: ListItemCreate, actor: Principal = Depends(_manage), db: AsyncSession = Depends(get_db)) -> dict:
        return await episode_lists.create_item(db, actor=actor, list_name=list_name, name=body.name, group_id=body.group_id)

    @router.patch("/{item_id}", response_model=ListItemOut)
    async def rename(item_id: int, body: ListItemRename, actor: Principal = Depends(_manage), db: AsyncSession = Depends(get_db)) -> dict:
        return await episode_lists.rename_item(db, actor=actor, list_name=list_name, item_id=item_id, name=body.name)

    @router.post("/{item_id}/deactivate", response_model=ListItemOut)
    async def deactivate(item_id: int, actor: Principal = Depends(_manage), db: AsyncSession = Depends(get_db)) -> dict:
        return await episode_lists.set_item_active(db, actor=actor, list_name=list_name, item_id=item_id, active=False)

    @router.post("/{item_id}/activate", response_model=ListItemOut)
    async def activate(item_id: int, actor: Principal = Depends(_manage), db: AsyncSession = Depends(get_db)) -> dict:
        return await episode_lists.set_item_active(db, actor=actor, list_name=list_name, item_id=item_id, active=True)

    @router.delete("/{item_id}", status_code=204)
    async def delete(item_id: int, actor: Principal = Depends(_manage), db: AsyncSession = Depends(get_db)) -> Response:
        await episode_lists.delete_item(db, actor=actor, list_name=list_name, item_id=item_id)
        return Response(status_code=204)

    return router


failure_types_router = _router("failure-types")
restore_actions_router = _router("restore-actions")
