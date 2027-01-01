"""Answers of the Phase 8 statistics. `null` means «no figure» (zero denominator or empty sample): shown as a dash."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class MetricOut(BaseModel):
    key: str
    title_fa: str
    unit: str
    formula_fa: str
    date_basis_fa: str
    provisional: bool


class CountPoint(BaseModel):
    key: str
    count: int


class CountSeries(BaseModel):
    total: int
    series: list[CountPoint]


class Durations(BaseModel):
    count: int
    mean_minutes: int | None
    median_minutes: int | None


class DurationPoint(Durations):
    key: str


class StopToRestore(Durations):
    monthly: list[DurationPoint]


class EquipmentRef(BaseModel):
    id: int
    code: str


class OldestStop(BaseModel):
    episode_id: int
    equipment: EquipmentRef
    started_at: datetime
    age_minutes: int
    downtime_minutes: int


class OpenStops(BaseModel):
    count: int
    oldest: OldestStop | None


class Reliability(BaseModel):
    equipment_count: int
    operating_minutes: int
    downtime_minutes: int
    failures: int
    availability: float | None
    mtbf_minutes: int | None


class ReliabilityPoint(Reliability):
    key: str


class ReliabilitySummary(Reliability):
    until: datetime
    monthly: list[ReliabilityPoint]


class FailureState(BaseModel):
    failures: CountSeries
    stop_to_restore: StopToRestore
    open_stops: OpenStops
    reliability: ReliabilitySummary


class TopEquipment(BaseModel):
    equipment: EquipmentRef
    stops: int


class CauseCount(BaseModel):
    kind: Literal["ITEM", "OTHER", "NONE"]
    item_id: int | None
    name: str | None
    group_id: int | None
    stops: int


class Sessions(BaseModel):
    closed_stops: int
    mean_sessions: float | None
    single_session_stops: int
    single_session_share: float | None


class SessionPoint(Sessions):
    key: str


class SessionSummary(Sessions):
    monthly: list[SessionPoint]


class TopStop(BaseModel):
    episode_id: int
    equipment: EquipmentRef
    started_at: datetime
    ended_at: datetime | None
    sessions: int


class FailureAnalysis(BaseModel):
    top_equipment: list[TopEquipment]
    causes: list[CauseCount]
    sessions: SessionSummary
    top_stops: list[TopStop]
