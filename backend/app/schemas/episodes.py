"""Failure-episode correction models (redesign-corrections). Requests forbid unknown fields; every time must carry a UTC
offset. A field that is absent is left alone; `ended_at: null` is refused by the service (an episode is never reopened here)."""
from datetime import datetime

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.schemas.reports import TagIn


class EpisodeCorrection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(max_length=400)  # the real limit (200 after trimming) is enforced by the service
    expected_updated_at: datetime  # the `updated_at` the manager saw, echoed back as served (naive = UTC, as SQLite serves it); a different one is 409 episode_changed
    started_at: AwareDatetime | None = None
    ended_at: AwareDatetime | None = None
    causes: list[TagIn] | None = None   # the WHOLE new list, first = main
    actions: list[TagIn] | None = None


class EpisodeChipOut(BaseModel):
    item_id: int | None
    name: str | None   # current name of the list item (a rename shows everywhere); None for a free text
    text: str | None


class EpisodeOut(BaseModel):
    id: int
    equipment_id: int
    group_id: int
    started_at: datetime
    ended_at: datetime | None
    start_entered_at_restore: bool
    updated_at: datetime
    causes: list[EpisodeChipOut]
    actions: list[EpisodeChipOut]
    downtime_minutes: int | None  # operating hours; None while the episode is open


class CausesChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    causes: list[TagIn] = Field(max_length=20)           # the WHOLE new list, first = main
    expected_causes: list[TagIn] = Field(max_length=20)  # the list the author saw; a different one is 409


class CausesOut(BaseModel):
    causes: list[EpisodeChipOut]
