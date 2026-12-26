# path: backend/app/api/parts.py
"""Units and consumable parts (redesign-parts-lists). Read: every signed-in role. Units are written by MANAGEMENT; parts
by `parts.edit` (EXPERT limits are checked in the service)."""
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_capability
from app.core.permissions import Capability as C, Principal
from app.db.session import get_db
from app.schemas.parts import MergeCandidateOut, PartCreate, PartOut, PartUpdate, SimilarPartOut, UnitIn, UnitOut
from app.services import parts

units_router = APIRouter(prefix="/units", tags=["units"])
parts_router = APIRouter(prefix="/parts", tags=["parts"])
_read = require_capability(C.REPORT_TYPES_VIEW)
_units = require_capability(C.REPORT_TYPES_MANAGE)
_edit = require_capability(C.PARTS_EDIT)


@units_router.get("", response_model=list[UnitOut])
async def list_units(include_inactive: bool = False, principal: Principal = Depends(_read), db: AsyncSession = Depends(get_db)):
    return await parts.list_units(db, principal, include_inactive=include_inactive)


@units_router.post("", response_model=UnitOut, status_code=201)
async def create_unit(body: UnitIn, actor: Principal = Depends(_units), db: AsyncSession = Depends(get_db)):
    return await parts.create_unit(db, actor=actor, name=body.name)


@units_router.patch("/{unit_id}", response_model=UnitOut)
async def rename_unit(unit_id: int, body: UnitIn, actor: Principal = Depends(_units), db: AsyncSession = Depends(get_db)):
    return await parts.rename_unit(db, actor=actor, unit_id=unit_id, name=body.name)


@units_router.post("/{unit_id}/deactivate", response_model=UnitOut)
async def deactivate_unit(unit_id: int, actor: Principal = Depends(_units), db: AsyncSession = Depends(get_db)):
    return await parts.set_unit_active(db, actor=actor, unit_id=unit_id, active=False)


@units_router.post("/{unit_id}/activate", response_model=UnitOut)
async def activate_unit(unit_id: int, actor: Principal = Depends(_units), db: AsyncSession = Depends(get_db)):
    return await parts.set_unit_active(db, actor=actor, unit_id=unit_id, active=True)


@units_router.delete("/{unit_id}", status_code=204)
async def delete_unit(unit_id: int, actor: Principal = Depends(_units), db: AsyncSession = Depends(get_db)):
    await parts.delete_unit(db, actor=actor, unit_id=unit_id)
    return Response(status_code=204)


@parts_router.get("", response_model=list[PartOut])
async def list_parts(group_id: int | None = None, source: Literal["all", "group", "general"] = "all",
                     q: str | None = Query(default=None, max_length=200), include_inactive: bool = False,
                     principal: Principal = Depends(_read), db: AsyncSession = Depends(get_db)):
    return await parts.list_parts(db, principal, group_id=group_id, source=source, q=q, include_inactive=include_inactive)


@parts_router.get("/similar", response_model=list[SimilarPartOut])
async def similar(name: str = Query(max_length=200), _: Principal = Depends(_edit), db: AsyncSession = Depends(get_db)):
    return await parts.similar_parts(db, name)


@parts_router.get("/merge-preview", response_model=list[MergeCandidateOut])
async def merge_preview(name: str = Query(max_length=200), actor: Principal = Depends(_edit), db: AsyncSession = Depends(get_db)):
    return await parts.merge_preview(db, actor, name)


@parts_router.post("", response_model=PartOut, status_code=201)
async def create_part(body: PartCreate, actor: Principal = Depends(_edit), db: AsyncSession = Depends(get_db)):
    return await parts.create_part(db, actor=actor, name=body.name, unit_id=body.unit_id, group_id=body.group_id,
                                   merge_part_ids=body.merge_part_ids)


@parts_router.patch("/{part_id}", response_model=PartOut)
async def update_part(part_id: int, body: PartUpdate, actor: Principal = Depends(_edit), db: AsyncSession = Depends(get_db)):
    return await parts.update_part(db, actor=actor, part_id=part_id, name=body.name, unit_id=body.unit_id)


@parts_router.post("/{part_id}/deactivate", response_model=PartOut)
async def deactivate_part(part_id: int, actor: Principal = Depends(_edit), db: AsyncSession = Depends(get_db)):
    return await parts.set_part_active(db, actor=actor, part_id=part_id, active=False)


@parts_router.post("/{part_id}/activate", response_model=PartOut)
async def activate_part(part_id: int, actor: Principal = Depends(_edit), db: AsyncSession = Depends(get_db)):
    return await parts.set_part_active(db, actor=actor, part_id=part_id, active=True)


@parts_router.delete("/{part_id}", status_code=204)
async def delete_part(part_id: int, actor: Principal = Depends(_edit), db: AsyncSession = Depends(get_db)):
    await parts.delete_part(db, actor=actor, part_id=part_id)
    return Response(status_code=204)
