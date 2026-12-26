# path: backend/app/schemas/parts.py
"""Units and consumable parts (redesign-parts-lists). Requests forbid unknown fields; real name limits are in the service."""
from datetime import datetime

from pydantic import BaseModel, Field, field_validator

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
    """Only the fields present change (an explicit null is refused); the group never does."""
    name: str | None = Field(default=None, max_length=200)
    unit_id: int | None = None

    @field_validator("name", "unit_id")
    @classmethod
    def not_null(cls, value):
        if value is None:
            raise ValueError("null is not allowed")
        return value


class SimilarPartOut(BaseModel):
    """What the duplicate check may show from any group: no ids of parts or units, no times."""
    group_id: int | None
    group_code: str | None
    name: str
    unit_name: str
    is_active: bool


class PartOut(BaseModel):
    id: int
    group_id: int | None
    group_code: str | None
    name: str
    unit_id: int
    unit_name: str
    is_active: bool
    updated_at: datetime
