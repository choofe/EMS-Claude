/** Mirrors the backend response models (docs/management-api.md). */
export interface AuthUser {
  id: number;
  username: string;
  full_name: string;
  role_code: string;
  role_label_fa: string;
  group_ids: number[];
  must_change_password: boolean;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  must_change_password: boolean;
  user: AuthUser;
}

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface User {
  id: number;
  /** null = a person without a login profile (no username, no role) */
  username: string | null;
  full_name: string;
  first_name: string | null;
  last_name: string | null;
  personnel_code: number | null;
  /** only sent to MANAGEMENT (AUDITOR never gets a number) */
  mobile: string | null;
  role_code: string | null;
  role_label_fa: string | null;
  has_login: boolean;
  login_enabled: boolean;
  is_active: boolean;
  must_change_password: boolean;
  group_ids: number[];
  /** active person with no group who is not MANAGEMENT/AUDITOR (one server definition, shared with the banner) */
  needs_group: boolean;
  created_at: string;
  updated_at: string;
}

export interface NoGroupAlert { count: number; show: boolean }

export interface Group {
  id: number;
  code: string;
  name: string;
  description: string | null;
  is_active: boolean;
  equipment_count: number;
  member_count: number;
  created_at: string;
  updated_at: string;
}

export interface Equipment {
  id: number;
  equipment_code: string;
  group_id: number;
  group_code: string;
  group_name: string;
  description: string | null;
  is_active: boolean;
  is_stopped: boolean;
  created_at: string;
  updated_at: string;
}

export interface ReportType {
  id: number;
  code: string;
  name_fa: string;
  is_failure: boolean;
  labor_mode: Mode;
  equipment_mode: Mode;
  help_fa: string | null;
  /** Built-in kind: never deactivated, only the help text is editable (`kind` is its code; null for manager-created types). */
  is_system: boolean;
  kind: string | null;
  followup_mode: Mode;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

/** Labor hours and equipment share one rule set per report type: required / optional (added on request) / none. */
export type Mode = "REQUIRED" | "OPTIONAL" | "NONE";

/** Report entry (docs/report-creation.md). */
export interface EntryConfig {
  favorites_only: boolean;       // the person picker's "starred only" switch, remembered per user on the server (Phase 6d)
  max_favorite_people: number;
  default_labor_minutes: number;
  max_participant_minutes: number;
  max_participants: number;
  max_description_length: number;
  future_tolerance_minutes: number;
  failure_advisory_minutes: number; // 0 = no hint
  groups: { id: number; code: string; name: string }[];
}
export interface Candidate { id: number; full_name: string; is_favorite?: boolean }
export interface Suggestions { suggestions: Candidate[] }
export interface QuickEquipment { id: number; equipment_code: string; group_id: number; group_code: string; description: string | null }
export interface QuickPick { recent: QuickEquipment[]; frequent: QuickEquipment[] }
export type FailureOutcome = "STOPPED" | "RESTORED";
/** One chip of a failure episode: exactly one of a list item and a free text. */
// the server returns a stored draft with BOTH keys, the unused one null
export type TagIn = { item_id: number; other_text?: null } | { item_id?: null; other_text: string };
export interface FailureState { equipment_id: number; open_episode: { id: number; started_at: string; start_entered_at_restore: boolean; causes?: EpisodeChip[]; cause_group_id?: number | null } | null }
export interface TagItem { id: number; group_id: number | null; name: string; is_active: boolean }
/** A list item as managers get it; `usage_count` (chips using it) is null for everyone else. */
export interface ManagedTagItem extends TagItem { usage_count: number | null }
export interface PartLine { part_id: number | null; name: string; unit_id: number; unit_name: string; quantity: number; note: string | null }
export interface PartLineIn { part_id: number | null; other_name: string | null; unit_id: number; quantity: string; note: string | null }
export interface DraftPartLine { part_id: number | null; other_name: string | null; unit_id: number | null; quantity: string | null; note: string | null }
export interface DraftPayload {
  attached_request?: { description: string | null; part_lines: DraftPartLine[] } | null;
  source_report_id?: number | null;
  part_lines?: DraftPartLine[];
  needs_followup?: boolean;
  ended_at?: string | null;
  time_unknown?: boolean;
  failure_outcome?: FailureOutcome | null;
  stop_notice_only?: boolean;
  stop_timing?: "SAME" | "EARLIER" | null;
  stop_entry?: "BEFORE" | "AT" | null;
  stop_before_hours?: string | null;
  stop_before_minutes?: string | null;
  stop_date_text?: string | null;
  stop_time_text?: string | null;
  expected_episode_id?: number | null;
  failure_causes?: TagIn[];
  expected_failure_causes?: TagIn[] | null;
  restore_actions?: TagIn[];
  equipment_id?: number | null;
  group_id?: number | null;
  report_type_id?: number | null;
  event_datetime?: string | null;
  description?: string | null;
  participants?: { user_id: number | null; name?: string | null; minutes: number }[];
}
export interface Draft { id: number; payload: DraftPayload; version: number; created_at: string; updated_at: string }
export interface ReportCreateBody {
  attached_request?: { description: string; part_lines: PartLineIn[] };
  source_report_id?: number;
  part_lines?: PartLineIn[];
  needs_followup?: boolean;
  ended_at?: string | null;
  time_unknown?: boolean;
  failure_outcome?: FailureOutcome | null;
  stop_notice_only?: boolean;
  stop_started_at?: string;
  expected_episode_id?: number | null;
  failure_causes?: TagIn[];
  expected_failure_causes?: TagIn[];
  restore_actions?: TagIn[];
  equipment_id?: number;
  group_id?: number;
  report_type_id: number;
  event_datetime: string;
  description: string;
  participants: { user_id: number; minutes: number }[];
  draft_id?: number;
  client_request_id?: string;
  confirm_stopped?: boolean;
}
export interface ReportCreated {
  attached_request?: { id: number; report_number: string } | null;
  id: number;
  report_number: string;
  equipment_id: number | null;
  equipment_code: string | null;
  group_id: number;
  group_code: string;
  report_type_id: number;
  is_general: boolean;
  event_datetime: string;
  created_at: string;
  description: string;
  participants: { user_id: number; full_name: string; minutes: number }[];
  already_created: boolean;
}

export interface Setting {
  key: string;
  label_fa: string;
  description: string;
  value: number;
  default: number;
  minimum: number;
  maximum: number;
  special_values: number[];
  is_default: boolean;
  updated_at: string | null;
  updated_by: number | null;
}

export interface Role {
  code: string;
  label_fa: string;
}

export interface Dashboard {
  active_users: number;
  inactive_users: number;
  active_equipment: number;
  inactive_equipment: number;
  active_groups: number;
  groups: { id: number; code: string; name: string; active_equipment: number; active_members: number }[];
}

/** Equipment import (docs/equipment-import.md). Reason-specific fields are omitted by the server when not relevant. */
export interface ImportRowError {
  row: number;
  equipment_code: string;
  code: string;
  found?: string;
  expected?: string;
  first_row?: number;
  existing_group_code?: string;
  existing_is_active?: boolean;
  bad_chars?: string[];
  column?: string;
}

export interface ImportPreview {
  group: { id: number; code: string; name: string };
  file_name: string;
  file_sha256: string;
  rows_total: number;
  valid_count: number;
  error_count: number;
  ignored_columns: string[];
  errors: ImportRowError[];
  sample: { row: number; equipment_code: string; description?: string }[];
}

export interface ImportCommit extends ImportPreview {
  batch_id: number;
  created_count: number;
}

export interface ImportBatch {
  id: number;
  group_id: number;
  group_code: string;
  group_name: string;
  file_name: string;
  created_by_name: string;
  created_at: string;
  created_count: number;
  rejected_count: number;
  remaining_count: number;
  report_count: number;
  undone_at: string | null;
  can_undo: boolean;
}

/** Reports read side (Phase 7a, docs/report-views.md). Labor fields are null when the viewer may not see them. */
export interface ReportColumn { key: string; label_fa: string; default_visible: boolean; sortable: boolean }
export interface Followup { done: boolean; done_at: string | null; done_by: { id: number; full_name: string } | null }
export interface ReportListItem {
  followup?: Followup | null; // null: this report does not ask for follow-up
  id: number;
  report_number: string;
  event_datetime: string;
  /** End of this report's work session (not of a failure); null when not given. */
  ended_at: string | null;
  /** Date-only report: `event_datetime` is a placeholder, show the date only. */
  time_unknown: boolean;
  /** Null for a `restricted` row. */
  created_at: string | null;
  /** True: a colleague's report seen without labor visibility; end time, creation time, lock state and minutes are null. */
  restricted: boolean;
  group: { id: number; code: string; name: string };
  report_type: { id: number; code: string; name_fa: string; is_failure: boolean; kind: string | null };
  equipment: { id: number; code: string } | null;
  is_general: boolean;
  creator: { id: number; full_name: string };
  description_summary: string;
  is_locked: boolean | null;
  my_minutes: number | null;
  total_minutes: number | null;
  people_count: number | null;
}
export interface ReportListPage { items: ReportListItem[]; next_cursor: string | null; other_group_reports_may_exist: boolean }
export interface ReportParticipant { user_id: number; full_name: string; minutes: number; is_me: boolean }
/** A material request made from the report on screen. `event_datetime` carries the day only. */
export interface LinkedRequest { id: number; report_number: string; followup_done: boolean; creator: { id: number; full_name: string }; event_datetime: string; part_lines: PartLine[] }
export type EpisodeRequest = Omit<LinkedRequest, "event_datetime">;
export interface ReportDetail extends ReportListItem {
  source?: { id: number; report_number: string } | null;
  requests?: LinkedRequest[];
  can_request?: boolean;
  part_lines?: PartLine[] | null;
  failure?: { role: "OPEN" | "SESSION" | "RESTORE" | "INSTANT"; episode_id: number | null; causes: EpisodeChip[]; actions: EpisodeChip[] } | null;
  can_mark_followup?: boolean;
  description: string;
  locked_at: string | null;
  participants: ReportParticipant[];
  participants_complete: boolean;
}
export interface ReportListQuery {
  date_from?: string; date_to?: string; report_type_id?: number; group_id?: number; equipment_id?: number; equipment_code?: string;
  report_number?: string; q?: string; general_only?: boolean; followup_pending?: boolean; mine?: boolean;
  sort_by?: "event_datetime" | "created_at"; order?: "asc" | "desc"; limit?: number; cursor?: string;
}

// ---- personnel import (Pe; backend: schemas/personnel_import.py). The mobile number never appears here.
export interface PersonnelRowError {
  row: number;
  first_name?: string;   // absent (never null) when the name itself is the problem
  last_name?: string;
  personnel_code: string;
  code: string;
  column?: string;
  max_groups?: number;
}
export type InvalidGroupReason = "malformed" | "unknown" | "inactive";
export interface PersonnelGroupIssue {
  row: number;
  first_name?: string;
  last_name?: string;
  personnel_code: number;
  invalid_groups: { token: string; reason: InvalidGroupReason }[];
}
export interface PersonnelPreview {
  file_name: string;
  file_sha256: string;
  rows_total: number;
  valid_count: number; // includes rows that still have invalid group codes
  error_count: number;
  group_issue_count: number;
  dropped_count?: number;
  ignored_columns: string[];
  errors: PersonnelRowError[];
  group_issues: PersonnelGroupIssue[];
  sample: { row: number; personnel_code: number; full_name: string; group_codes: string[] }[];
  file_conflict_count?: number;   // clusters still undecided: none of their rows is importable, the commit is refused
  file_conflicts?: PersonnelFileConflict[];
  // preview only (Pi); absent keys mean «none». `mobile` keys exist only for holders of personnel.mobile.view.
  same_name_in_file?: PersonnelSameNameInFile[];
  same_name_count?: number;
  same_names?: PersonnelSameNameRow[];
}
export interface PersonnelSameNameMatch {
  full_name: string;
  personnel_code?: number;     // absent for an old person without a code
  group_codes: string[];
  is_active: boolean;
  has_profile: boolean;
  mobile?: string;
}
export interface PersonnelSameNameRow {
  row: number;
  first_name: string;
  last_name: string;
  personnel_code: number;
  mobile?: string;
  matches_total: number;
  matches: PersonnelSameNameMatch[];
}
export interface PersonnelFileRow {
  row: number;
  first_name: string;
  last_name: string;
  personnel_code: number;
  group_codes: string[];
  mobile?: string;
}
/** Rows linked by a shared code or mobile; the manager keeps ONE row (the others are dropped) or drops them all. */
export interface PersonnelFileConflict {
  shared: ("personnel_code" | "mobile")[];
  same_name: boolean;
  rows: PersonnelFileRow[];
}
/** Importable rows with one name but different code AND mobile: a plain warning. */
export interface PersonnelSameNameInFile { rows: PersonnelFileRow[] }
export interface PersonnelCommit extends PersonnelPreview {
  batch_id: number;
  created_count: number;
}
/** Import history (Pg backend, Ph UI). `status` is computed live by the server. */
export interface PersonnelImportBatch {
  id: number;
  kind: string;
  file_name: string;
  created_at: string;
  created_by_name: string;
  created_count: number;
  rejected_count: number;
  removed_count: number;
  remaining_count: number;
  status: "complete" | "partial" | "cancelled";
  undone_at: string | null;
}
export interface PersonnelBatchPerson {
  id: number;
  first_name: string | null;
  last_name: string | null;
  full_name: string;
  personnel_code: number | null;
  group_codes: string[];
  is_active: boolean;
  has_profile: boolean;
  mobile?: string | null;
}
export interface PersonnelCancelPreview {
  batch_id: number;
  remaining_count: number;
  removable_count: number;
  exempt_count: number;
  exempt_reasons: { profile: number; reports: number; participation: number; stars: number };
  fingerprint: string;
}
export interface PersonnelCancelResult { batch_id: number; removed_count: number; kept_count: number }
export type PersonnelCorrection =
  | { row: number; op: "replace"; token: string; to: string }
  | { row: number; op: "remove"; token: string }
  | { row: number; op: "drop" };

/** `GET /users/same-name` (the «new person» form): never blocks; absent or null personnel code = an old person without one. */
export interface SameNameCheck {
  matches_total: number;
  matches: { full_name: string; personnel_code: number | null; group_codes: string[]; is_active: boolean; has_profile: boolean; mobile: string | null }[];
}

/** Failure summary (redesign-failure-summary, docs/report-creation.md). Rows follow the reports-list visibility rule. */
export interface EpisodeChip { item_id: number | null; name: string | null; text: string | null }
export interface SummaryReport extends ReportListItem {
  episode_role: "OPEN" | "SESSION" | "RESTORE" | "INSTANT" | "REQUEST";
  overlaps_with?: { id: number; report_number: string }[] | null; // null/absent: the viewer gets no such information
}
export interface EpisodeSummary {
  id: number;
  equipment: { id: number; code: string };
  group: { id: number; code: string; name: string };
  started_at: string;
  ended_at: string | null;
  is_open: boolean;
  start_entered_at_restore: boolean;
  downtime_minutes: number;
  /** Open episode only: downtime up to NOW (display; label «تا اکنون»). */
  downtime_so_far_minutes: number | null;
  operating_day_minutes: number;
  causes: EpisodeChip[];   // the first one is the main cause
  can_edit_causes?: boolean;
  cause_group_id?: number | null; // new cause items: all-groups ones and this group's; null = all-groups only
  actions: EpisodeChip[];
  /** Null in the compact entries of `recent_closed`. */
  reports: SummaryReport[] | null;
  reports_complete: boolean | null;
  my_minutes_total: number | null;
  person_minutes_total: number | null;
}
export interface StoppedItem {
  id: number;
  equipment: { id: number; code: string };
  group: { id: number; code: string; name: string };
  started_at: string;
  start_entered_at_restore: boolean;
  downtime_so_far_minutes: number;
  operating_day_minutes: number;
  causes: EpisodeChip[];
  opening_report: { id: number; report_number: string } | null;
}
export interface EquipmentFailureState {
  equipment: { id: number; code: string };
  state: "STOPPED" | "OK";
  open_episode: EpisodeSummary | null;   // null while STOPPED when the viewer may not see that episode
  recent_closed: EpisodeSummary[];
  report_count: number;
  closed_count: number;
}

export interface Unit { id: number; name: string; is_active: boolean; usage_count: number | null } // usage: managers only
export interface Part { id: number; group_id: number | null; group_code: string | null; name: string; unit_id: number; unit_name: string; is_active: boolean }
export interface SimilarPart { group_id: number | null; group_code: string | null; name: string; unit_name: string; is_active: boolean }
export interface MergeCandidate extends Part { usage_count: number } // report lines that would move

/** Phase 8 statistics (docs/kpi.md). `null` = no figure (zero denominator or empty sample): shown as a dash. */
export interface KpiMetric { key: string; title_fa: string; unit: string; formula_fa: string; date_basis_fa: string; provisional: boolean }
export type KpiPeriod = "day" | "month" | "year";
export interface KpiEquipment { id: number; code: string }
export interface KpiDurations { count: number; mean_minutes: number | null; median_minutes: number | null }
export interface KpiReliability { equipment_count: number; operating_minutes: number; downtime_minutes: number; failures: number; availability: number | null; mtbf_minutes: number | null }
export interface KpiFailureState {
  failures: { total: number; series: { key: string; count: number }[] };
  stop_to_restore: KpiDurations & { monthly: (KpiDurations & { key: string })[] };
  open_stops: { count: number; oldest: { episode_id: number; equipment: KpiEquipment; started_at: string; age_minutes: number; downtime_minutes: number } | null };
  reliability: KpiReliability & { until: string; monthly: (KpiReliability & { key: string })[] };
  by_group: KpiGroupFailures[];
}
export interface KpiGroup { id: number; code: string; name: string }
export interface KpiGroupFailures { group: KpiGroup; equipment_count: number; failures: number; failures_per_equipment: number | null; downtime_minutes: number; availability: number | null; closed_stops: number; mean_restore_minutes: number | null }
export interface KpiKindCounts { failure: number; monitoring: number; topic: number; material_request: number; other: number; total: number }
export interface KpiActivities {
  reports: KpiKindCounts & { series: (KpiKindCounts & { key: string })[]; by_group: (KpiKindCounts & { group: KpiGroup })[] };
  repair_sessions: { total: number; series: { key: string; count: number }[]; by_group: { group: KpiGroup; count: number }[] };
  requested_parts: { equipment: KpiEquipment; lines: number }[];
}
/** Person-minutes. */
export interface KpiHours { failure: number; monitoring: number; other: number; total: number }
export interface KpiLabor extends KpiHours {
  series: (KpiHours & { key: string })[];
  by_group: (KpiHours & { group: KpiGroup })[];
  people: (KpiHours & { user: { id: number; full_name: string } })[];
}
export interface KpiMembership { member_minutes: number; non_member_minutes: number; total_minutes: number }
export interface KpiMyLabor extends KpiMembership {
  by_kind: KpiHours;
  series: (KpiMembership & { key: string })[];
  non_member: { group_name: string; equipment_code: string | null; report_type: string; minutes: number }[];
  my_reports: KpiKindCounts;
}
export interface KpiSessions { closed_stops: number; mean_sessions: number | null; single_session_stops: number; single_session_share: number | null }
export interface KpiCause { kind: "ITEM" | "OTHER" | "NONE"; item_id: number | null; name: string | null; group_id: number | null; stops: number }
export interface KpiFailureAnalysis {
  top_equipment: { equipment: KpiEquipment; stops: number }[];
  causes: KpiCause[];
  sessions: KpiSessions & { monthly: (KpiSessions & { key: string })[] };
  top_stops: { episode_id: number; equipment: KpiEquipment; started_at: string; ended_at: string | null; sessions: number }[];
}
