"""Report-entry request/response models (Phase 6). Requests forbid unknown fields.

Time values: `event_datetime` must carry a UTC offset (naive values are rejected, not guessed); the server
stores UTC. `minutes` is the only labor unit the API accepts — the UI converts hours+minutes to minutes."""
from datetime import datetime
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from app.models.parts import MAX_PART_LINES
from app.models.report_participant import MAX_PARTICIPANT_MINUTES
from app.schemas.parts import PartLineIn, PartLineOut

MAX_DESCRIPTION_LENGTH = 5000
MAX_PARTICIPANTS = 30


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ParticipantIn(_Request):
    user_id: int
    minutes: int = Field(ge=1, le=MAX_PARTICIPANT_MINUTES)


class TagIn(_Request):
    """One chip of a failure episode: EITHER a list item OR a short free text («سایر»), never both (redesign-lists)."""
    item_id: int | None = None
    other_text: str | None = Field(default=None, max_length=100)  # the real limit (50 after trimming) is enforced by the service

    @model_validator(mode="after")
    def _one_of(self) -> "TagIn":
        if (self.item_id is None) == (self.other_text is None):
            raise ValueError("exactly one of item_id and other_text")
        return self


class AttachedRequestIn(_Request):
    """A material request filed together with its base report (redesign-request-atomic). Equipment, group, stop and time
    are the base report's; only what the request itself says is sent."""
    description: str = Field(max_length=MAX_DESCRIPTION_LENGTH * 2)
    part_lines: list[PartLineIn] = Field(default_factory=list, max_length=MAX_PART_LINES)


class ReportCreate(_Request):
    equipment_id: int | None = None  # may be omitted only for report types whose equipment_mode is not REQUIRED
    group_id: int | None = None  # required exactly when equipment_id is omitted; must match the equipment's group otherwise
    report_type_id: int
    event_datetime: AwareDatetime
    ended_at: AwareDatetime | None = None  # end of THIS report's work session (not of a failure)
    time_unknown: bool = False  # date-only report (MONITORING only): only the date of event_datetime counts, see report_timing
    description: str = Field(max_length=MAX_DESCRIPTION_LENGTH * 2)  # real limit enforced after trimming
    participants: list[ParticipantIn] = Field(default_factory=list, max_length=MAX_PARTICIPANTS)
    part_lines: list[PartLineIn] = Field(default_factory=list, max_length=MAX_PART_LINES)
    draft_id: int | None = None
    # MATERIAL_REQUEST only: the report this request was made from. Equipment, group and stop then come from that report.
    source_report_id: int | None = Field(default=None, ge=1, le=2**31 - 1)
    # A material request filed in the same transaction, with this report as its source: both are stored or neither.
    attached_request: AttachedRequestIn | None = None
    # Built-in FAILURE kind only (redesign Rb): exactly one outcome, and the open episode the form saw (null = none open);
    # the server reads the real state itself and answers 409 failure_state_changed when they differ. Rejected for other kinds.
    failure_outcome: Literal["STOPPED", "RESTORED"] | None = None
    expected_episode_id: int | None = None
    # Only on the report that OPENS an episode: it only announces the stop, so it has no end and no participants.
    stop_notice_only: bool = False
    # Only when an episode opens with recorded work (OPEN, INSTANT) and the stop began BEFORE that work (redesign-stop-time);
    # absent = the stop began with the work. A notice has one time only: its event_datetime.
    stop_started_at: AwareDatetime | None = None
    # Chips (redesign-lists): causes when the report OPENS an episode (OPEN, INSTANT), actions when it CLOSES one (RESTORE,
    # INSTANT); the first of each is the main one; the service enforces the 1..3 count (the cap here only bounds the payload).
    failure_causes: list[TagIn] = Field(default_factory=list, max_length=20)
    restore_actions: list[TagIn] = Field(default_factory=list, max_length=20)
    # RESTORE only: sent with `failure_causes` to CHANGE the causes of the stop; the list the form showed.
    expected_failure_causes: list[TagIn] | None = Field(default=None, max_length=20)
    needs_followup: bool = False  # only types with followup_mode OPTIONAL take a choice; REQUIRED ones always ask
    # Idempotency key: the form makes one per submission attempt chain; the same key never creates a second report.
    confirm_stopped: bool = False  # date-only MONITORING on a stopped equipment: filed knowingly
    client_request_id: str | None = Field(default=None, min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


class ParticipantOut(BaseModel):
    user_id: int
    full_name: str
    minutes: int


class CreatedRef(BaseModel):
    id: int
    report_number: str


class ReportCreated(BaseModel):
    id: int
    report_number: str
    equipment_id: int | None
    equipment_code: str | None
    group_id: int
    group_code: str
    report_type_id: int
    is_general: bool
    event_datetime: datetime
    created_at: datetime
    ended_at: datetime | None = None
    time_unknown: bool = False
    description: str
    participants: list[ParticipantOut]
    part_lines: list[PartLineOut] = Field(default_factory=list)
    episode_id: int | None = None  # failure episode this report belongs to (FAILURE, or a linked material request)
    episode_role: str | None = None  # OPEN | SESSION | RESTORE | INSTANT | REQUEST
    followup_requested: bool = False
    source_report_id: int | None = None
    attached_request: CreatedRef | None = None  # the material request filed together with this report
    already_created: bool = False  # True when the idempotency key matched a report created by an earlier attempt


# ---- drafts: everything optional, minutes may be 0 while the form is half filled
class DraftParticipant(_Request):
    user_id: int | None = None
    # Display name remembered by the form so a restored draft can show it even when the person cannot be looked up
    # (e.g. no equipment chosen yet). Purely cosmetic and never trusted: submit uses user_id only.
    name: str | None = Field(default=None, max_length=128)
    minutes: int = Field(default=0, ge=0, le=MAX_PARTICIPANT_MINUTES)


class DraftPartLine(_Request):
    part_id: int | None = None
    other_name: str | None = Field(default=None, max_length=200)
    unit_id: int | None = None
    quantity: str | None = Field(default=None, max_length=16)  # as typed
    note: str | None = Field(default=None, max_length=400)


class DraftAttachedRequest(_Request):
    description: str | None = Field(default=None, max_length=MAX_DESCRIPTION_LENGTH * 2)
    part_lines: list[DraftPartLine] = Field(default_factory=list, max_length=MAX_PART_LINES)


class DraftPayload(_Request):
    equipment_id: int | None = None
    group_id: int | None = None
    report_type_id: int | None = None
    event_datetime: AwareDatetime | None = None
    ended_at: AwareDatetime | None = None
    time_unknown: bool = False
    description: str | None = Field(default=None, max_length=MAX_DESCRIPTION_LENGTH * 2)
    participants: list[DraftParticipant] = Field(default_factory=list, max_length=MAX_PARTICIPANTS)
    # FAILURE form (redesign-form). Stored as typed and never trusted: creation re-reads the state and validates every rule.
    failure_outcome: Literal["STOPPED", "RESTORED"] | None = None
    expected_episode_id: int | None = None  # the open episode the author saw when choosing the outcome
    stop_notice_only: bool = False
    # Stop start as typed (redesign-stop-time); null timing = the author has not answered yet.
    stop_timing: Literal["SAME", "EARLIER"] | None = None
    stop_entry: Literal["BEFORE", "AT"] | None = None
    stop_before_hours: str | None = Field(default=None, max_length=8)
    stop_before_minutes: str | None = Field(default=None, max_length=8)
    stop_date_text: str | None = Field(default=None, max_length=16)
    stop_time_text: str | None = Field(default=None, max_length=8)
    failure_causes: list[TagIn] = Field(default_factory=list, max_length=20)
    restore_actions: list[TagIn] = Field(default_factory=list, max_length=20)
    expected_failure_causes: list[TagIn] | None = Field(default=None, max_length=20)
    needs_followup: bool = False
    source_report_id: int | None = None
    attached_request: DraftAttachedRequest | None = None  # not filed yet: it goes with the report this draft becomes
    part_lines: list[DraftPartLine] = Field(default_factory=list, max_length=MAX_PART_LINES)


class DraftCreate(_Request):
    payload: DraftPayload


class DraftUpdate(_Request):
    payload: DraftPayload
    version: int = Field(ge=1)


class DraftOut(BaseModel):
    id: int
    payload: dict
    version: int
    created_at: datetime
    updated_at: datetime


class PersonOut(BaseModel):
    id: int
    full_name: str


class CandidateOut(PersonOut):
    """A person the caller may list in this report. `is_favorite` is the caller's own private star (Phase 6d)."""
    is_favorite: bool = False


class SuggestionsOut(BaseModel):
    """Quick-add people (Phase 6c): ids and names only, never minutes."""
    suggestions: list[PersonOut]


class FavoriteRemovedOut(BaseModel):
    can_restore: bool  # starring the same person again would be accepted right now (he is usable and the list is below the quota)


class FavoritesFilterIn(_Request):
    favorites_only: bool


class FavoritesFilterOut(BaseModel):
    favorites_only: bool


class QuickEquipmentOut(BaseModel):
    id: int
    equipment_code: str
    group_id: int
    group_code: str
    description: str | None


class QuickPickOut(BaseModel):
    recent: list[QuickEquipmentOut]
    frequent: list[QuickEquipmentOut]


class EntryGroupOut(BaseModel):
    id: int
    code: str
    name: str


class EntryConfigOut(BaseModel):
    """Everything the entry form needs besides the lists it searches: limits, the author's default labor, and the
    groups the caller may file general (equipment-less) reports in."""
    favorites_only: bool = False  # the picker's "starred only" switch (stored per user on the server, Phase 6d)
    max_favorite_people: int = 25
    default_labor_minutes: int
    max_participant_minutes: int
    max_participants: int
    max_description_length: int
    future_tolerance_minutes: int
    failure_advisory_minutes: int = 20  # advisory only: a restored failure shorter than this suggests a Monitoring report
    groups: list[EntryGroupOut]


class EpisodeCauseOut(BaseModel):
    item_id: int | None
    name: str | None
    text: str | None


class OpenEpisodeOut(BaseModel):
    id: int
    started_at: datetime
    start_entered_at_restore: bool
    causes: list[EpisodeCauseOut]
    cause_group_id: int | None


class FailureStateOut(BaseModel):
    """What the FAILURE form needs: whether the equipment has an open stop (times only; no people, no labor)."""
    equipment_id: int
    open_episode: OpenEpisodeOut | None


class HeartbeatOut(BaseModel):
    ok: bool
    server_time: datetime
