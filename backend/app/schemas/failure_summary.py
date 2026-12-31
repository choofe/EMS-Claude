"""Read models of the failure summary (redesign-failure-summary). Nothing here is stored: every field is derived."""
from datetime import datetime

from pydantic import BaseModel

from app.schemas.episodes import EpisodeChipOut
from app.schemas.report_views import EquipmentRef, GroupRef, PartLineOut, PersonRef, ReportListItem


class OverlapRef(BaseModel):
    id: int
    report_number: str


class SummaryReport(ReportListItem):
    episode_role: str  # OPEN / SESSION / RESTORE / INSTANT / REQUEST
    # Earlier-submitted reports of this episode whose session time intersects this one («to be checked», not an error).
    # `null` for a viewer who may not have this information at all (USER); `[]` = checked, nothing found.
    overlaps_with: list[OverlapRef] | None = None


class EpisodeSummary(BaseModel):
    id: int
    equipment: EquipmentRef
    group: GroupRef
    started_at: datetime
    ended_at: datetime | None
    is_open: bool
    start_entered_at_restore: bool
    # Operating-hours downtime. Closed: the whole episode. Open: `downtime_so_far_minutes` runs up to NOW (display only,
    # label it «تا اکنون»); `counted_downtime_minutes` runs only up to the end of the previous Tehran day (what statistics may
    # use: today's reports may still close it). A closed episode has both equal.
    downtime_minutes: int
    downtime_so_far_minutes: int | None = None
    counted_downtime_minutes: int
    operating_day_minutes: int  # length of one operating day: the «day» of a displayed downtime
    causes: list[EpisodeChipOut]   # first = main
    can_edit_causes: bool = False  # this viewer, now; the server checks again on the change
    cause_group_id: int | None = None  # new cause items: all-groups ones and this group's; None = all-groups only
    actions: list[EpisodeChipOut]
    # The four fields below are `null` when they were NOT computed (the compact entries of `recent_closed`); never a false zero.
    reports: list[SummaryReport] | None = None   # only the reports the viewer may see, oldest first
    reports_complete: bool | None = None         # False when the episode has reports the viewer cannot see
    my_minutes_total: int | None = None
    person_minutes_total: int | None = None      # only when the viewer sees EVERY labor row of EVERY report of the episode
    stats_cutoff: datetime         # the instant «end of the previous day» used for `counted_downtime_minutes`


class StoppedItem(BaseModel):
    id: int
    equipment: EquipmentRef
    group: GroupRef
    started_at: datetime
    start_entered_at_restore: bool
    downtime_so_far_minutes: int
    counted_downtime_minutes: int
    operating_day_minutes: int  # length of one operating day: the «day» of a displayed downtime
    causes: list[EpisodeChipOut]
    opening_report: dict | None   # {id, report_number} when the viewer may see it
    stats_cutoff: datetime


class EquipmentFailureState(BaseModel):
    equipment: EquipmentRef
    state: str  # STOPPED / OK: whether an episode is open at all, independent of the viewer's right to its details
    open_episode: EpisodeSummary | None  # null while STOPPED when the open episode belongs to a group the viewer cannot see
    recent_closed: list[EpisodeSummary]  # newest first, at most 5, reports omitted for brevity
    report_count: int  # active reports of this equipment that the viewer may see (the reports-list rule)
    closed_count: int  # ALL closed episodes the viewer may see, not only the recent ones


class EpisodeRequest(BaseModel):
    """One material request of a stop. No time: a colleague's request shows its day only, and nothing here needs it."""
    id: int
    report_number: str
    followup_done: bool
    creator: PersonRef
    part_lines: list[PartLineOut]
