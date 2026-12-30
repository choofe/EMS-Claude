"""Read-side models of reports (Phase 7a). Labor fields are `None` whenever the viewer may not see them."""
from datetime import datetime

from pydantic import BaseModel, ConfigDict, StrictBool

from app.schemas.episodes import EpisodeChipOut
from app.schemas.parts import PartLineOut


class GroupRef(BaseModel):
    id: int
    code: str
    name: str


class TypeRef(BaseModel):
    id: int
    code: str
    name_fa: str
    is_failure: bool
    kind: str | None = None  # built-in kind code, None for manager-created types


class EquipmentRef(BaseModel):
    id: int
    code: str


class PersonRef(BaseModel):
    id: int
    full_name: str


class FollowupOut(BaseModel):
    done: bool
    done_at: datetime | None
    done_by: PersonRef | None


class ReportListItem(BaseModel):
    id: int
    report_number: str
    event_datetime: datetime
    created_at: datetime | None  # None for a `restricted` row
    ended_at: datetime | None = None  # end of this report's work session; None for a `restricted` row
    time_unknown: bool = False  # date-only report: event_datetime is a placeholder, show the date only
    group: GroupRef
    report_type: TypeRef
    equipment: EquipmentRef | None  # None only for general reports
    is_general: bool
    creator: PersonRef
    description_summary: str
    is_locked: bool | None  # None for a `restricted` row
    # True: a colleague's report seen by a viewer who may not see its labor (a USER). Only the identifying fields and the
    # description are filled; `created_at`, `ended_at`, `is_locked` and every minute/people field are None, because the
    # start together with the end (or the creation time) would let him estimate working hours. His own row stays in
    # `participants` of the detail.
    restricted: bool = False
    my_minutes: int | None  # the viewer's own labor row, if he participates
    total_minutes: int | None  # only where the viewer may see ALL labor rows of this report
    people_count: int | None
    followup: FollowupOut | None = None  # None: this report does not ask for follow-up
    # Filled by the list (also the equipment history) and the detail, restricted rows too; None where not provided.
    part_lines: list[PartLineOut] | None = None


class ReportListOut(BaseModel):
    items: list[ReportListItem]
    next_cursor: str | None
    # Set only with an equipment filter and a viewer who is not organisation-wide: this equipment has reports of a
    # group he cannot see (it was moved). Deliberately a flag, never a number.
    other_group_reports_may_exist: bool = False


class ParticipantOut(BaseModel):
    user_id: int
    full_name: str
    minutes: int
    is_me: bool


class ReportFailureOut(BaseModel):
    role: str  # OPEN | SESSION | RESTORE | INSTANT
    episode_id: int | None = None  # null: the stop belongs to a group the viewer cannot see
    causes: list[EpisodeChipOut]  # first = main; empty when the episode belongs to a group the viewer cannot see
    actions: list[EpisodeChipOut]


class ReportRef(BaseModel):
    id: int
    report_number: str


class LinkedRequestOut(ReportRef):
    followup_done: bool
    creator: PersonRef
    event_datetime: datetime  # the DAY only (08:00 Asia/Tehran), for every viewer: the screens show no more than that
    part_lines: list[PartLineOut] = []


class ReportDetail(ReportListItem):
    source: ReportRef | None = None  # the report this material request was made from
    requests: list[LinkedRequestOut] = []  # material requests made from this report
    can_request: bool = False  # offer «request part» on this report
    failure: ReportFailureOut | None = None  # null: not attached to a stop
    description: str
    locked_at: datetime | None
    participants: list[ParticipantOut]
    participants_complete: bool  # False: the viewer sees only his own row (or none)
    can_mark_followup: bool = False


class FollowupIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    done: StrictBool


class ColumnOut(BaseModel):
    key: str
    label_fa: str
    default_visible: bool
    sortable: bool
