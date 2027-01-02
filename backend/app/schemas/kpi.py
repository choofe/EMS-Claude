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


class GroupRef(BaseModel):
    id: int
    code: str
    name: str


class GroupFailures(BaseModel):
    group: GroupRef
    equipment_count: int
    failures: int
    failures_per_equipment: float | None
    downtime_minutes: int
    availability: float | None
    closed_stops: int
    mean_restore_minutes: int | None


class FailureState(BaseModel):
    by_group: list[GroupFailures]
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


# ------------------------------------------------------------------------------------------ activities and work hours
class KindCounts(BaseModel):
    failure: int
    monitoring: int
    topic: int
    material_request: int
    other: int
    total: int


class KindCountsPoint(KindCounts):
    key: str


class GroupKindCounts(KindCounts):
    group: GroupRef


class ReportCounts(KindCounts):
    series: list[KindCountsPoint]
    by_group: list[GroupKindCounts]


class GroupCount(BaseModel):
    group: GroupRef
    count: int


class RepairSessions(CountSeries):
    by_group: list[GroupCount]


class RequestedParts(BaseModel):
    equipment: EquipmentRef
    lines: int


class Activities(BaseModel):
    reports: ReportCounts
    repair_sessions: RepairSessions
    requested_parts: list[RequestedParts]


class Hours(BaseModel):
    """Person-minutes."""
    failure: int
    monitoring: int
    other: int
    total: int


class HoursPoint(Hours):
    key: str


class GroupHours(Hours):
    group: GroupRef


class PersonRef(BaseModel):
    id: int
    full_name: str


class PersonHours(Hours):
    user: PersonRef


class LaborHours(Hours):
    series: list[HoursPoint]
    by_group: list[GroupHours]
    people: list[PersonHours]


class OtherGroupWork(BaseModel):
    group_name: str
    equipment_code: str | None
    report_type: str
    minutes: int


class Membership(BaseModel):
    member_minutes: int
    non_member_minutes: int
    total_minutes: int


class MembershipPoint(Membership):
    key: str


class MyLabor(Membership):
    by_kind: Hours
    series: list[MembershipPoint]
    non_member: list[OtherGroupWork]
    my_reports: KindCounts
