# path: backend/app/schemas/parts.py
"""Units and consumable parts (redesign-parts-lists). Requests forbid unknown fields; real name limits are in the service."""
from datetime import datetime

from pydantic import BaseModel, Field

from app.schemas.admin import Request


class UnitIn(Request):
    name: str = Field(min_length=1, max_length=100)


class UnitOut(BaseModel):
    id: int
    name: str
    is_active: bool
    usage_count: int | None = None  # managers only


class PartCreate(Request):
    name: str = Field(min_length=1, max_length=200)
    unit_id: int
    group_id: int | None = None  # null = the general list


class PartUpdate(Request):
    """Only the fields present change; the group never does."""
    name: str | None = Field(default=None, max_length=200)
    unit_id: int | None = None


class PartOut(BaseModel):
    id: int
    group_id: int | None
    group_code: str | None
    name: str
    unit_id: int
    unit_name: str
    is_active: bool
    updated_at: datetime
