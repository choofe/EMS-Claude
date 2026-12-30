# path: backend/app/schemas/parts.py
"""Units and consumable parts (redesign-parts-lists). Requests forbid unknown fields; real name limits are in the service."""
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.parts import MAX_PART_NOTE_LENGTH, MAX_PART_QUANTITY
from app.schemas.admin import Request


class PartLineIn(Request):
    """EITHER a list part OR a free name («سایر»). `unit_id` is the unit the author saw: for a list part it must still be
    the part's unit."""
    part_id: int | None = None
    other_name: str | None = Field(default=None, max_length=200)  # real limit enforced after trimming
    unit_id: int
    quantity: Decimal = Field(gt=0, le=MAX_PART_QUANTITY, decimal_places=2)
    note: str | None = Field(default=None, max_length=MAX_PART_NOTE_LENGTH)

    @model_validator(mode="after")
    def _one_of(self) -> "PartLineIn":
        if (self.part_id is None) == (self.other_name is None):
            raise ValueError("exactly one of part_id and other_name")
        return self


class PartLineOut(BaseModel):
    part_id: int | None  # None: «سایر»
    name: str
    unit_id: int
    unit_name: str
    quantity: float
    note: str | None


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
    # MANAGEMENT only: the group parts of this name (from the preview) to merge into the new general part.
    merge_part_ids: list[int] | None = Field(default=None, max_length=1000)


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


class MergeCandidateOut(PartOut):
    usage_count: int  # report lines that would move to the general part
