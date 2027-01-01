# Report creation (Phase 6)

Create a maintenance report, with server-side drafts. Capability `REPORT_CREATE`: USER/EXPERT within their groups,
MANAGEMENT everywhere, **AUDITOR none (403)**. Report detail/history/editing = Phase 7.

## Endpoints (`/reports`)
| Endpoint | Purpose |
|---|---|
| `POST /reports` | Create. Body: `report_type_id`, `event_datetime` (ISO **with offset**; naive = 422), `description`, `participants[{user_id, minutes}]` (rules by the type's `labor_mode`), `equipment_id` and/or `group_id` (see *General reports*), optional `draft_id`, optional `client_request_id` (idempotency key, below). `201` returns the report (`report_number`, snapshot `group_id`/`group_code`, participants). Unknown body fields (e.g. `created_by`, `group_id`) → 422: they can never be client-supplied. |
| `GET /reports/entry-config` | Form constants: `default_labor_minutes` (setting `DEFAULT_LABOR_MINUTES`, default 30), limits, the groups the caller may file general reports in, and (Phase 6d) the caller's `favorites_only` switch and `max_favorite_people` (setting `FAVORITE_PEOPLE_MAX`, default 25). |
| `GET /reports/participant-candidates?equipment_id=` **or** `?group_id=` (exactly one) `&q=&limit=&favorites_only=` | Users the caller may list as participants for that equipment's group. Returns only `{id, full_name, is_favorite}` (`is_favorite` = the caller's OWN star, Phase 6d). `favorites_only=true` narrows the list to the caller's starred people; the eligibility filter is always applied first. |
| `GET /reports/participant-suggestions?equipment_id=` **or** `?group_id=` (exactly one) | Quick-add people (Phase 6c): `{suggestions: [{id, full_name}]}`, see *Quick-add people*. Ids and names only. |
| `PUT /reports/favorite-people/{user_id}` · `DELETE …` | Star / un-star a colleague (Phase 6d, below). Both idempotent. `PUT` → `204`; `DELETE` → `200 {can_restore}`: true only when starring the same person again would be accepted right now (still usable and below the quota). |
| `PUT /reports/favorites-filter` | Body `{favorites_only: bool}`: remembers the picker's «فقط ستاره‌دارها» switch for the caller on the server. |
| `GET /reports/equipment-quick-pick?limit=` | The caller's **own** recent / most-used equipment (active, still in scope). |
| `POST /reports/heartbeat` | Session liveness ping (401/403 if the session is gone) + server time. Writes nothing. Idle timeout = Phase 9b. |
| `GET/POST /reports/drafts`, `GET/PUT/DELETE /reports/drafts/{id}` | Private drafts (below). |

## Rules enforced on the server (whatever the client or a draft says)
- **Equipment** must be in the caller's scope and active. Missing and not-yours both answer `404 equipment_not_found` (no existence oracle); inactive → `409 equipment_inactive`.
- **Report type** active (`409 report_type_inactive`; unknown `404`). Types are organisation-wide (per-group types: future, see below).
- **Group snapshot**: `reports.group_id` = `equipment.group_id` at creation, frozen. The equipment row is read `FOR SHARE`, so a concurrent equipment move either finishes first (new group is used) or waits for the report to commit.
- **Participants**: count by `labor_mode` (below), ≤30, active users, each at most once (`422 participant_duplicate`), `minutes` integer 1–1440 (`422`). Eligibility (one function, `participant_filter`, used by both the candidate list and the create check → `422 participant_not_allowed` + `user_ids`):
  USER → members of the report's group (default), or any active user when `REPORT_USER_PARTICIPANTS_ALL_USERS`=1 (e.g. a helper from another group; default 0) · EXPERT → any active user (`REPORT_EXPERT_PARTICIPANTS_ALL_USERS`=1, default) or group members (=0) · MANAGEMENT → any active user. The two settings are independent (per role) and MANAGEMENT-editable.
- **`event_datetime`**: converted to UTC; more than 5 minutes in the future → `422 event_in_future`.
- **`description`**: trimmed, line breaks kept, 1–5000 chars (`422 invalid_description`).
- **DB integrity** (migration `f6c3d9a7b104`): `UNIQUE(report_id, user_id)` and `CHECK 0 < minutes ≤ 1440` on `report_participants`.
- **Audit**: one `report.create` row: `report_number, equipment_id, group_id, report_type_id, event_datetime, participant_count, total_minutes, from_draft`. No description text, no participant ids, no secrets.

## Report types: labor and equipment modes, general reports (2026-10-22)
`report_types` has two management-editable rule sets that share ONE vocabulary (they only steer validation of NEW reports, so they may change even when reports use the type):

| mode | meaning | server rule | entry form |
|---|---|---|---|
| `REQUIRED` (default; the 4 seeded types) | mandatory | labor: ≥1 participant (`422 labor_required`); equipment: must be given (`422 equipment_required`) | always shown; labor is **pre-filled with the author and `DEFAULT_LABOR_MINUTES`**; removing the author asks for confirmation then warns; submitting with nobody listed is blocked with «ساعت کاری وارد نشده است» |
| `OPTIONAL` | added on the author's request | may be omitted | hidden behind «اضافه کردن ساعات افراد - اختیاری» / «افزودن تجهیز - اختیاری» |
| `NONE` | cannot be added | participants → `422 labor_not_allowed`; equipment → `422 equipment_not_allowed` | not shown |

- Fields: `labor_mode`, `equipment_mode` (`POST/PATCH /report-types`), plus `help_fa` (≤300 chars, optional guide shown behind the «؟» of the type picker; explicit `null` clears it). The old `ON_REQUEST` was merged into `OPTIONAL`; `equipment_required` became `equipment_mode` (migration `b8e5f2a9c326`).
- A type whose `equipment_mode` is not `REQUIRED` makes a **general report** (letter-like: spare-part request, failure warning, detailed analysis). Without equipment, `group_id` is **required** and checked against the caller's scope (outside it = `404 group_not_found`, same as missing; inactive = `409 group_inactive`; the group row is read `FOR SHARE`). If both equipment and group are sent they must agree (`422 group_mismatch`). The report gets the next number of its group like any other, and `reports.is_general` (snapshot of `equipment_mode != REQUIRED`, frozen like `group_id`) marks it for future list filters/tags. DB rule: `CHECK (equipment_id IS NOT NULL OR is_general)`. Equipment-less reports never appear in equipment history or the quick-pick; group-scoped visibility works unchanged because it uses `reports.group_id`.
- The default 30 minutes is a **form pre-fill, never a silent server insert**: the author sees it and can change it, and an empty list is rejected rather than papered over.
No general type is seeded; MANAGEMENT creates them under Report Types.

## Built-in kinds and the session end (redesign `Ra`, 2026-12-18)

Migration `e7c3a9d5b184`. Design record: Handoff, Section 3 «Report redesign».

* `report_types` gets `is_system`, `kind` and `followup_mode`. Four built-in kinds are seeded: `FAILURE` «خرابی», `MONITORING` «پایش», `MATERIAL_REQUEST` «درخواست متریال», `TOPIC` «موضوعی» (definitions: `app/core/report_kinds.py`; a PostgreSQL test checks that the migration says the same). The database keeps `is_system` and `kind` together (`ck_report_types_system_iff_kind`) and each kind unique, so a manager-created type can never claim the protection.
* A built-in kind can never be deactivated, and only its `help_fa` is editable: any other change returns `409 system_report_type_locked` with the field names (a value equal to the current one is not a change). The API accepts neither `is_system` nor `kind`. The old types (Minor/Major failure, periodic service, inspection) are untouched; the Supervisor deactivates them.
* `reports.ended_at` is the end of THIS report's work session (not of a failure); `reports.time_unknown` marks a date-only report. Rules in `app/services/report_timing.py`, all `422`: `end_before_start`, `end_in_future` (5-minute tolerance as for the start), `participant_minutes_exceed_session` (carries `session_minutes` and `user_ids`; applies only when both start and end are given), `time_unknown_not_allowed` (the built-in `MONITORING` kind only), `time_unknown_with_end`, `event_in_future` (date-only: the date, in `Asia/Tehran`, may not be after today).
* A date-only report is stored at 08:00 `Asia/Tehran` of the given date (the date is read in `Asia/Tehran` from the `event_datetime` sent); screens must not show that time as real.
* Existing reports got `ended_at = event_datetime + 8 hours` in the migration; the minutes rule is not applied to them retroactively.
* `GET /reports` and the detail return `ended_at`, `time_unknown` and `report_type.kind`; the creation response, the idempotent retry and the draft payload carry the two new fields.
* Web UI (`Ra`): the report-types page shows «سیستمی» instead of the active/inactive status for a built-in kind, has no deactivate button for it and locks every field of its edit dialog except the help text; the reports list and detail show only the date («ساعت نامشخص») for a date-only report. The report-entry form does not yet send `ended_at` or `time_unknown`, and a draft saved by another client with those fields loses them when the web form autosaves it: the form letter must carry them.
* A type code that clashes with a built-in kind stops the migration with the SQL that frees the code (`UPDATE report_types SET code = '<CODE>_OLD' ...`); the API cannot change a code.
* Not in `Ra` (built in `Rb`, next section): failure episodes and `episode_id`, the stopped/restored rules. Still later: optional description per kind, parts lines, the follow-up flag itself, the form UI.

## Failure episodes and the stopped/restored rules (redesign `Rb`, 2026-12-19)
Backend only; the form UI comes in `Rd`. Migration `a8d4c1e7f963`. Code: `app/models/failure_episode.py`, `app/services/failure_episodes.py`, hook in `report_creation`.

* **Episode** (`failure_episodes`): one stop of one equipment: `started_at` = start of the session of the opening report, `ended_at` = end of the session of the closing one (NULL while open), `start_entered_at_restore`, `group_id` (snapshot at open). The database allows ONE open episode per equipment (partial unique index `uq_failure_episodes_one_open`) and requires `ended_at > started_at`. Times live only on the episode; their correction by MANAGEMENT is a later letter.
* **Report link**: `reports.episode_id` + `episode_role` (set by the backend, both or neither, CHECK): `OPEN` (reported stopped, opened it), `SESSION` (work session, still stopped), `RESTORE` (closed an open episode), `INSTANT` (no episode was open; opened and closed by this one report, flagged `start_entered_at_restore`). Those four roles belong to built-in `FAILURE` reports only; Monitoring never attaches, even on a stopped equipment. A material request has its own role, `REQUEST` (below).
* **Request**: `failure_outcome` (`STOPPED` | `RESTORED`, required for `FAILURE`, `422 failure_outcome_required`; `422 failure_outcome_not_allowed` for other kinds) and `expected_episode_id` (the open episode the form saw, null = none). The server reads the real state under the lock; a different answer is `409 failure_state_changed` (`open_episode_id` in the detail) and nothing is written. `GET /reports/failure-state?equipment_id=` returns the open episode (id, `started_at`, flag, causes; no people or labor) for the equipment the caller may file in.
* **Rules** (open episode? / outcome → role): no / `RESTORED` → `INSTANT`: end and labor mandatory. no / `STOPPED` → `OPEN`: end and labor mandatory, unless `stop_notice_only` (see below; changed by `redesign-notice`). yes / `STOPPED` → `SESSION`: end and labor mandatory. yes / `RESTORED` → `RESTORE`: end and labor mandatory, end after the episode start (`422 end_before_episode_start`). Missing: `422 ended_at_required`, `422 labor_required`. The report's own session start is always asked; the failure start comes from the open episode. When a report opens an episode, the stop may be recorded as earlier than its work (next section).
* **No overlap**: a new episode (`OPEN`, `INSTANT`) may not overlap an earlier one of the same equipment (`422 episode_overlap`; touching is allowed).
* **Concurrency**: a `FAILURE` report locks the equipment row `FOR UPDATE` (others `FOR SHARE`) and then the open episode row; lock order: equipment → report type → [group] → draft → episode → `report_sequences` (a later episode-correction path takes equipment → episode and never the draft). The partial index is the last defence (an `IntegrityError` becomes `409 failure_state_changed`). An identical retry (same author and key) that waited behind the winner gets the winner's report (the key is re-checked after the equipment lock), and `GET /reports/failure-state` takes the equipment `FOR SHARE` so an equipment move cannot slip between its scope check and the episode read.
* **Audit**: `failure_episode.open` / `failure_episode.close` (INSTANT writes both) plus `episode_id` and `episode_role` in the `report.create` metadata.
* **Deployment requirement (review finding, 2026-12-19)**: never run a pre-`Rb` instance against a database that an `Rb` instance has used: an older writer accepts a legacy built-in `FAILURE` report without touching the episode (both link columns may be NULL), and the new code cannot reconstruct the missing transition. Cut over in one step; the same rule as for `7c` (`docs/auth.md`).
* **Not in `Rb`**: failure-type and restore-action lists (the text description stays mandatory), downtime and operating hours, the failure summary, stopped-equipment list, MANAGEMENT corrections, the UI. A draft saved by another client loses `failure_outcome`/`expected_episode_id` (as with `ended_at`): `Rd` must carry them. Until `Rd`, the current web form cannot file a `FAILURE` report (it sends no outcome).

### «Only announcing the stop» (`redesign-notice`)
`stop_notice_only` (default false, also kept in the draft) is allowed only on the report that opens an episode. Such a report has NO end (`422 stop_notice_with_end`) and NO participants (`422 stop_notice_with_labor`); on any other failure situation it is `422 stop_notice_not_allowed`, on other report kinds `422 failure_outcome_not_allowed`. It is not stored on the report (a failure report without an end is such a notice, or a test report from before this change); `report.create` audit metadata records it. Deploy backend and frontend together and refresh open tabs: an older page cannot open a stop without work, an older API refuses the new field.

### Stop start before the work (`redesign-stop-time`)
`stop_started_at` (optional, with UTC offset) is accepted only from a report that opens an episode AND records work (`OPEN`, `INSTANT`); it becomes the episode's `started_at`, while the report keeps its own `event_datetime`. Absent = the stop began with the work. No migration.
- `422 stop_start_not_before_work` (not strictly before the work start), `422 stop_start_not_allowed` (notice, `SESSION`, `RESTORE`), `422 failure_outcome_not_allowed` (other kinds), `422 episode_overlap` (runs into the previous episode; touching is allowed).
- Audit: `start_before_work` on `failure_episode.open`/`close`, `stop_started_at` on `report.create`.
- Form: asked only of `OPEN` with work and `INSTANT`, with nothing preselected; «before» (hours and minutes, counted from the work start) or date and time; the resulting date and time is shown; more than 24 hours before the work needs a confirmation (client only). A notice's date field is titled as the stop start. Drafts keep the input as typed (`stop_timing`, `stop_entry`, `stop_before_hours`, `stop_before_minutes`, `stop_date_text`, `stop_time_text`).
- Only MANAGEMENT can change the start afterwards (corrections, API only).
- Deploy and roll back backend and frontend together: an older API refuses the new fields, and an older page filing a draft that holds an earlier start drops it, so the stop is recorded from the work start.

## Failure causes and restore actions: lists and chips (`redesign-lists`, 2026-12-19)
Backend only (migration `b9e5d2f8a074`). The form UI came later; the management page is `/lists` (see `frontend.md`).

- **Lists.** `failure_types` and `restore_actions`: `id`, `name` (at most 50 characters), `name_key`, `group_id` (NULL = usable in every group; fixed at creation), `is_active`. Names are compared on a folded key (`fold_text`: spaces, ZWNJ, Arabic yeh/kaf, case), inactive items included: unique inside a group and among the all-groups items, and a group item may not repeat an all-groups name (service rule under an advisory lock), so two groups may each have one name (migration `a3f7c1d9b265`). The migration seeds two demo items per list (all groups): «خرابی قطعه», «خارج شدن از تنظیم» / «تعویض قطعه», «تنظیم مجدد»; MANAGEMENT can deactivate or delete them while unused.
- **Management API** (read for every role, group items only for the caller's groups, AUDITOR and MANAGEMENT all): `GET|POST /failure-types`, `PATCH /{id}` (rename only), `POST /{id}/activate|deactivate`, `DELETE /{id}` (only while no chip references the item, else `409 list_item_in_use`); the same under `/restore-actions`. Writing: failure types `failure_types.edit` (MANAGEMENT: all; EXPERT: items of own groups, all-groups items `403`, other groups' items `404`); restore actions `report_types.manage` (MANAGEMENT only). Inactive items and `usage_count` are shown only for items the caller may write. Every change is audited (`failure_type.*`, `restore_action.*`); a rename records the old and new name and the number of chips already using the item. A rename changes the meaning of old reports too: the administrator decides whether it is a spelling fix or whether a new item plus deactivating the old one is right.
- **Chips.** `episode_tags`: one row per chip of an episode, `kind` `CAUSE` / `ACTION`, `position` 1..3 (1 = the main one: the headline statistics count only position 1, so their total equals the number of episodes; the others are secondary), and EITHER a list item OR a free text («سایر», at most 50 characters). Database rules: exactly one of item and text, the item belongs to the kind's list, one row per `(episode, kind, position)`, a list item at most once per episode, `RESTRICT` on the item (a used item can only be deactivated).
- **Request.** `failure_causes` and `restore_actions`: lists of `{item_id}` or `{other_text}` (never both), at most 3 each. Rules by role (`422`; `409`/`422` codes as before): `OPEN` needs 1-3 causes (`failure_cause_required`), `RESTORE` needs 1-3 actions (`restore_action_required`), `INSTANT` needs both, `SESSION` carries neither; a chip kind the role does not take is `failure_tags_not_allowed`; chips on any other report kind are `failure_outcome_not_allowed`. Also `too_many_tags`, `tag_duplicate` (same item or same folded text twice), `invalid_tag_text`, `tag_item_unavailable` (missing, inactive, or a group item of another group; carries `item_ids`). The description stays mandatory text.
- **Locks.** After the open episode and before `report_sequences`, the chosen list items are locked `FOR SHARE` in id order; an administrator's rename, deactivation or deletion locks only that item row `FOR UPDATE`. So the two either serialise (a deactivation that commits first refuses the chip; one that waits keeps it) or the deletion is refused as in use. Tested on PostgreSQL with held locks.
- **Audit.** `failure_episode.open` carries `causes`, `failure_episode.close` carries `actions` (item id or text).
- **Not in this letter:** the CLI import of the lists from a file (Post-MVP-1, before the pilot), the management page, showing chips in reports and the failure summary (`redesign-failure-summary`), MANAGEMENT corrections of chips (`redesign-downtime`), the form (`redesign-form`, which must also carry `failure_causes` and `restore_actions` in drafts).
- **Since `redesign-form`:** the draft payload also carries `failure_outcome`, `expected_episode_id`, `failure_causes` and `restore_actions` (stored as typed; creation validates everything again), and the web form sends all of them with `ended_at`/`time_unknown`.
- **Group rule after a move.** A group item is accepted only when its group equals BOTH the group frozen on the episode and the equipment's current group; after a management move of stopped equipment only all-groups items qualify (no cross-group reference is created).
- **Deployment requirement:** like `Rb`, never run an older instance against a database this version has used (an old writer would accept a FAILURE report without chips). Conversely, an `Rb`-contract caller gets `422` on opening, restoring and instant fixes until it sends chips; the shipped web form cannot file a FAILURE report before `redesign-form` anyway, so do not deploy for real use before that letter. The downgrade also refuses while a list was changed by MANAGEMENT.

## Part lines (`redesign-parts-lines`)
`POST /reports` takes `part_lines` (at most 30): `part_id` OR `other_name` («سایر», at most 80), `unit_id`, `quantity` (> 0, at most 1,000,000, up to 2 decimals), `note` (at most 200). Stored in `report_parts` in the order sent.

- (`redesign-request-link`) One kind, one purpose: lines are «consumed» on `FAILURE` work reports and «needed» on a `MATERIAL_REQUEST`, which needs at least one (`part_lines_required`). Every other report (`TOPIC`, `MONITORING`, manager-created types, «فقط اعلام توقف») answers `part_lines_not_allowed`. Lines stored earlier on such reports stay readable. A topic is followed up only when its author asks.
- Migration `e4a7c2b9d610` seeds the main units (data only; an existing unit of the same name is kept). Its downgrade removes only unreferenced ones.
- Form: the section is titled by the meaning above; each row has one name box that suggests similar listed parts, and text that matches none is sent as «سایر» (a name typed in full picks the listed part); a changed unit asks for the quantity again. A material request shows no date boxes. Three or more named lines keep a draft even without text. «درخواست قطعه» on an open stop opens the form as a request for that stop. The copied text ends with the lines (no line notes).
- Usable parts: general ones and those of the report's group (`part_not_found`), active (`part_inactive`), each once per report (`part_duplicate`).
- `unit_id` is always sent. For a list part it must equal the part's unit (`part_unit_changed`), so a quantity typed against another unit is never stored; for «سایر» it must be an active unit.
- Lines keep their unit when the part's unit changes. Statistics must group by part AND unit.
- Read: `part_lines` in the report detail and in `GET /reports` (also the equipment history), restricted rows included. The stop screens return `null`.
- Drafts keep `part_lines` as typed (`quantity` is text).

## Material request on a stopped equipment (`redesign-parts-episode`)

* The built-in material request takes an OPTIONAL equipment (migration `d2f6b8a4c571`).
* If it names an equipment that has an OPEN stop when it is submitted, the backend links it: `episode_id` + `episode_role = REQUEST`. The server dates every material request itself (below). A request without that equipment never links.
* **Dates**: `event_datetime` of a material request is the server's creation time; `event_datetime`, `ended_at` and `time_unknown` sent by the client are ignored, with or without equipment. A later editing path must not let anyone change it.
* `expected_episode_id` (optional; the «request part» button of an episode page sends it): if that stop is no longer the open one, `409 failure_state_changed`. On any other report it stays refused.
* A request is listed under the episode but is NOT a work session: it is not held to the episode's time bounds and is left out of corrections, the restore check and person-minutes (it has no end, so it takes no part in overlap marks). Its report detail has no `failure` block. Code that reasons about the sessions of an episode must skip this role.
* The downgrade refuses once any request is linked.

## Request made from a report (`redesign-request-link`)
`POST /reports` of a `MATERIAL_REQUEST` takes an optional `source_report_id` (`reports.source_report_id`, written once).

- **Source:** a `TOPIC` report, or a `FAILURE` work report (`OPEN` with work, or `SESSION`) while THAT stop is open. Never a stop notice, `RESTORE`, `INSTANT`, `MONITORING` or a request (`422 source_not_eligible`); a closed stop is `409 source_stop_closed`.
- **Taken from the source:** equipment, group and, for a failure source, the stop (`episode_role = REQUEST`). A topic source follows the ordinary rule (joins the equipment's open stop, if any). The client may omit `equipment_id` / `group_id` or repeat them; anything else, or `expected_episode_id`, is `422 source_mismatch`. On another kind: `422 source_not_allowed`.
- **Right to file:** `report.create` in the source's (frozen) group, else `404 source_report_not_found`. So after the equipment moves to another group, the source's group still files the request there and the new group does not. An inactive equipment is `409 equipment_inactive`, an inactive source group `409 group_inactive`. A topic source never joins a stop of another group.
- **Database:** the foreign key is `(source_report_id, group_id)`, so both ends share a group; the downgrade refuses once a link exists.
- **Locks:** equipment (`FOR SHARE`), report type, group (no equipment only), source (`FOR SHARE`), then draft and the rest. The equipment lock keeps the stop from being closed before the request commits. A retry with the same `client_request_id` returns the stored report even after the stop closed.
- **Read:** the report detail adds `source`, `requests` (`id`, `report_number`, `followup_done`, `creator`, `event_datetime` = the day only for every viewer, `part_lines`), both limited to visible reports, and `can_request` (whether to offer the button; creation checks again). Drafts keep `source_report_id`.
- No limit on requests per source; no duplicate detection. A request is not a work session.
- **Moved equipment** (`redesign-request-links`): no request, direct or from a topic, joins a stop of a group other than its own; a direct request naming that stop gets `409 failure_state_changed` with no id.
- **Web** (`redesign-request-links`): «درخواست قطعه» on the report page (`can_request`) opens `/reports/new?source=<id>`. Kind, equipment and group are fixed by the source; «حذف ارتباط» turns it into an ordinary request. Drafts keep `source_report_id`. A form that already holds something is never overwritten. The report page lists both directions. 
- **Web, request inside its base** (`redesign-request-compose`): «افزودن درخواست قطعه» on a topic, or on failure work whose stop stays open. Equipment, group and stop follow the base; a change of base shows a banner. A base that cannot carry it keeps the content and asks at submit whether to file without it. Deleting it asks first. Drafts and the device copy keep `attached_request`; the success screen shows both numbers. Errors of the request are prefixed «در درخواست قطعه». Part lines an old draft holds on a kind that takes none are named in a warning.
- **Later:** equipment editing (`7d`) must refuse a report that has a link; soft delete (`7e`) needs a rule for a source with requests.

## Request filed with its base report (`redesign-request-atomic`)
`POST /reports` of the base report takes an optional `attached_request: {description, part_lines}`. One transaction: both reports or neither, and a refusal burns no number. The base gets the first number, the request the next one. The response (and a retry with the same `client_request_id`) has `attached_request: {id, report_number}`, else `null`.

- **Which base:** the same rule as a source above: a `TOPIC`, or a `FAILURE` work report (`OPEN` or `SESSION`). Anything else, or a base that is itself made with `source_report_id`, is `422 source_not_eligible`; the client drops the request and submits again.
- **Taken from the base:** equipment, group, stop and the server's time. A topic follows the ordinary rule (joins the equipment's open stop, if any). The request is linked through `source_report_id`.
- **Request rules:** at least one part line (`part_lines_required`). Domain errors of the request's own description and lines carry `in_request: true`; schema errors (e.g. quantity 0) name `attached_request` in their `loc` instead.
- **Locks:** the request's type right after the base type; the part lines of both reports are locked together (id order). No source lock: the base row is this transaction's own insert.
- **Drafts** keep a pending `attached_request: {description, part_lines}`; nothing is filed until the base is submitted. The web form does not read it yet.

## Numbering and concurrency
Part lines lock their parts, then the units of «سایر» lines (`FOR SHARE`, id order), before the sequence; a delete or merge of a part therefore waits for the report, or the report finds the part gone.
One transaction, fixed lock order: equipment (`FOR SHARE`; `FOR UPDATE` for `FAILURE` reports) → report type (`FOR SHARE`, so a concurrent `is_failure` freeze serialises with us) → group (`FOR SHARE`, general reports only) → draft (`FOR UPDATE`) → `report_sequences` (`INSERT … ON CONFLICT DO NOTHING`, then `UPDATE … SET last_number = last_number+1 RETURNING`) → inserts → audit → commit.
The sequence row lock is taken last and released at commit, so concurrent creators queue on it, numbers are unique, and a failed creation rolls the counter back (**no gaps from failures**). `UNIQUE(report_number)` is the last line of defence. Format `YY-GROUPCODE-NNN`, YY = Jalali year of `created_at` (Asia/Tehran), frozen in `report_jalali_year`.
`created_at` is set once by the service at INSERT; no endpoint can change it.

## One submission = one report (idempotency key, 2026-10-24)
The form makes one random `client_request_id` (8-64 chars `[A-Za-z0-9_-]`) per submission attempt chain and sends the SAME key on every retry. `reports` stores it with `UNIQUE(created_by, client_request_id)` (migration `c9f6a3b0d437`; NULLs never collide, so API clients without a key are unaffected).
- The first request creates the report (`201`). Any later request with the same key by the same author — e.g. a retry after the response was lost on flaky Wi-Fi — returns **that report** (`200`, `already_created: true`) and creates nothing: no second number, no doubled labor hours. The key lookup happens before the draft check, so a retry still succeeds although the first attempt already consumed the draft.
- A retry that carries both the key and the (already consumed) `draft_id` — including a parallel one that was waiting on the draft's row lock while the winner committed — is answered with the report, never with `draft_not_found`: when the draft is missing the key is looked up once more before the 404.
- Two attempts racing on one key: the loser's transaction (including its sequence increment) is rolled back and it receives the winner's report. A failed attempt (validation, scope, ...) does not use the key up. Keys are per author.
- Separately, the draft still protects against a SECOND device/tab that holds the same draft: its submit gets `404 draft_not_found`, and the web form then refuses a plain retry — it asks the author to confirm explicitly («ثبت به‌عنوان گزارش جدید», which uses a new key).

## Quick-add people (Phase 6c, approved 2026-10-31; simplified after Amin's manual test)
`GET /reports/participant-suggestions` helps the author fill the labor list. **Source = reports the caller CREATED (active only)**: reports where the caller was merely a participant are never used (that would expose colleagues' report/labor rows to a USER). The response has ids and names only, never minutes.
- Ranked pool, best first, capped at **15**: (1) people who appear in **at least 2** of the caller's own reports of the **last 30 days** (by number of such reports, then most recent, then name); (2) then the people of the caller's **most recent own report, of any age** (by name), so an author who files only every few months still gets suggestions.
- The constants live in `services/report_creation.py` (`FREQUENT_WINDOW`, `FREQUENT_MIN_REPORTS`, `FREQUENT_POOL`), deliberately not settings. (A separate "previous report" row and an "add all" button existed in the first version and were removed on purpose; the latest report now only fills the same single list.)
- Every person is re-checked with `participant_filter` for the group of the chosen equipment/group (the same single eligibility function as the candidate list and the create check); the author and inactive users are never suggested. Equipment/group outside the caller's scope answers `404`, AUDITOR `403`, both or neither id `422`. No table or migration.
- The form (`LaborSection`) shows one chip row labelled «بر اساس گزارشات قبلی:» once equipment/group is known: the first **5** people of the pool who are not already listed. Picking one brings the next person of the pool in. A chip adds the person with `DEFAULT_LABOR_MINUTES`, fills a blank row first, never exceeds `max_participants`. A failed request just means no chips.

## Favorite people (Phase 6d, approved 2026-11-01)
A user's private starred shortlist for the person picker. It is a personal convenience, not history: no audit entry, hard delete on un-star, never in analytics/export, readable only by its owner (another user's list is simply never queried). Tables `favorite_people` (composite key `(owner_id, favorite_user_id)`, `CHECK owner <> favorite`) and `user_report_preferences` (`favorites_only`, one row per user, upserted); migration `d0b8c4f1a539`.
- **Star time:** the target must be active and eligible in **at least one group the caller may file in** (`participant_filter_any_group`, which shares `_unrestricted` with `participant_filter` so the two rules cannot drift; a parity test checks it). Missing, inactive and ineligible targets give the **same `404 person_not_found`** (no id probing); starring yourself `422 favorite_self`; AUDITOR `403`. Stars are global: no per-group lists (managers star like everybody else).
- **Quota:** setting `FAVORITE_PEOPLE_MAX` (default 25, 1–100) counts only stars the caller can still use (active and eligible now). Past it: `409 favorites_limit_reached` (+`limit`). Re-starring an existing star is never "new". Lowering the setting deletes nothing; while a user is over the quota an un-star offers no undo (the screen says so), by design: an undo would raise the count above the quota again. The check runs under a `FOR NO KEY UPDATE` lock on the owner's user row, so parallel stars cannot exceed it.
- **Use time:** every list/candidate query applies `participant_filter` for the report's group first; a star never adds anybody and a stale star for someone no longer eligible is simply not shown (it can still be removed). Creating a report re-checks participants as always: a star grants nothing.
- **UI:** when a person picker is open, a star next to the search box switches between «همه» and «فقط ستاره‌دارها» (search works in both). The choice is stored on the server (follows the user to other devices). Every listed person has a star at the far end of the row (large target, tapping it does not select the person). In starred-only mode un-starring removes the person at once, with no confirmation. Every un-star shows its own message at the top of the page (under the app bar) with «بازگردانی» and a close button; newer messages push older ones down (at most 4), each leaves after about 5–6 seconds, and each undo restores only its own person. The author's own row has no star. Order: alphabetical (user-defined order: future).
- The 6c chip row is unchanged and independent of the stars.

## Drafts (one per user)
Server-side table `report_drafts` (`user_id`, JSON `payload`, `version`). A draft is **not** a report: no number, never in analytics/export, visible to its owner only (another user's id → 404, same as missing).
- **One draft per user** (decided 2026-10-22; fixed in code, no setting — lifting it later needs no migration). Creating a second one → `409 draft_limit_reached`: the client treats it as "another tab/device already has a draft". Creation locks the user row (`FOR NO KEY UPDATE`) so parallel creates cannot exceed it.
- **Submitting any report consumes the author's drafts**: the named `draft_id` is locked (`FOR UPDATE`; missing → `404 draft_not_found` unless the idempotency key already matches), and **all** drafts of the author are deleted in the same transaction. The web UI always submits from a draft (creating one first if needed).
- **Saves** = `PUT` with the `version` last seen; stale → `409 draft_version_conflict` (+`current_version`), nothing overwritten. `404` on a save means the draft was submitted/deleted elsewhere: the client stops and must NOT recreate it. Payload fields are all optional and untrusted; ids in a draft are validated only at submit. Each draft participant may carry a display `name` (≤128 chars) so a restored draft can show it when the person cannot be looked up; it is cosmetic and never used for authorization.
- *When* the client pushes a draft to the server is a UI policy (large texts only; see `docs/frontend.md`), not a server rule.
- When both a device-local copy and a newer-based server draft exist, the author chooses (nothing is shown or saved until then). The chooser shows the full Jalali date-time of both copies, says the server copy may come from this same device, and marks the newer one «جدیدتر» only when the two stamps differ by at least a minute (device and server clocks are not synchronised). The version not chosen is kept for «بازگرداندن».
- Not done (future): stale-draft cleanup job, offline queue beyond the device-local copy (Phase 11).

## Tests
`tests/test_failure_episodes.py` (SQLite) and `tests/postgres/test_failure_episodes_pg.py` (concurrent stops/restores/sessions/instant fixes, the index, migration downgrade guard) cover `Rb`. `tests/test_report_creation.py`, `tests/test_quick_add.py` and `tests/test_favorite_people.py` (SQLite) and `tests/postgres/test_report_creation_pg.py` (+ `test_favorite_people_pg.py`: parallel stars respect the quota, duplicates and star/unstar races end consistent, constraints exist in the migrated schema) (10, real concurrency: 40 parallel creates → numbers 1..40 exactly; failures burn no number; 8 parallel submits of one draft → 1 report; parallel draft creates respect the limit; stale saves never overwrite; creation waits for an in-flight equipment move). Mutation-checked: removing equipment scope, participant filter, draft ownership (read and submit), future check, duplicate check, draft consumption, limit, version check, sequence row lock, equipment `FOR SHARE`, draft row lock, user-row lock, and the labor-mode / equipment-required / group-scope / group-mismatch / inactive-group / `is_general` rules each makes a test fail.

## Future (not built)
- Report types restricted per group (needs a `report_type_groups` mapping + admin UI); today all active types are offered to everyone.
- Phase 7 must handle `equipment_id IS NULL` in report detail/lists and add the "general" tag/filter (`is_general`).
- Idempotency key for API clients that submit without a draft (the web UI always submits from a draft, creating one first if needed).

## Downtime on operating hours (redesign-downtime)

Backend only; no migration, no new table. Downtime counts ONLY the part of a failure episode inside the operating day,
on every calendar day, in `Asia/Tehran` (Supervisor's rule: stopped 11:00 today, restored 15:00 tomorrow = 12 + 7 = 19 h).

- Settings (registry in `runtime_settings.py`, edited under `/settings`, audited): `OPERATING_DAY_START_MINUTE` (default
  480 = 08:00, 0..1439), `OPERATING_DAY_END_MINUTE` (default 1440 = 24:00, 1..1440) and
  `FAILURE_ADVISORY_MINUTES` (default 20, 0..240; 0 = no warning). A write that would leave start >= end is
  `422 operating_hours_invalid` (change the two one at a time in an order that keeps the pair valid); a hand-edited row
  that breaks the pair is read as the defaults, never as zero downtime.
- `app/services/downtime.py` is PURE (no database, no clock): `downtime_minutes(start, end, hours, clip_from=, clip_to=)`;
  `episode_downtime_minutes(start, end_or_None, now, hours, ...)` measures an OPEN episode up to the `now` the caller
  injects, so the stopped-equipment list and the statistics decide for themselves whether and how to show an open
  episode (decision for `redesign-failure-summary`). `clip_from`/`clip_to` cut an episode to a statistics window.
  Reversed or empty spans are 0.
- The advisory threshold is advice, not a rule: `is_below_advisory(start, end, minutes)` is true when a closed episode
  lasted (wall-clock) less than the threshold; `GET /reports/entry-config` returns `failure_advisory_minutes` and the
  form (`redesign-form`) shows the soft «Monitoring report?» hint. Short failures may still be registered and are counted.
- Concurrency (CodeRabbit, PR #37): the two operating-hours settings are validated as a pair, and an absent row cannot
  be locked with `FOR UPDATE`, so every writer of either key first takes one transaction-level advisory lock
  (`pg_advisory_xact_lock`, held until commit) and only then reads the other half; this also removes the opposite-order
  row-lock deadlock. Test: `tests/postgres/test_operating_pair_race_pg.py` (mutation without the lock fails it).
- Not here (next sub-phase `redesign-corrections`): MANAGEMENT-only corrections of episode times and chips with audit.

## Corrections of a failure episode (`redesign-corrections`)

Backend only; no migration; no screen uses it yet (the manager UI comes with `redesign-form` and later). New capability
`failure_episodes.correct` (MANAGEMENT only; AUDITOR and every other role get 403). `GET /failure-episodes/{id}` returns the
episode (times, chips with the CURRENT item names, `downtime_minutes` on operating hours, `updated_at`) and
`POST /failure-episodes/{id}/corrections` changes it. The times of an episode live only there; this is the only way to change
them, never the normal report edit.

- Body: `reason` (mandatory, trimmed, at most 200 characters), `expected_updated_at` (the stamp the manager saw; a different one
  is `409 episode_changed`), and any of `started_at`, `ended_at` (timezone required) and `causes` / `actions` (the WHOLE new
  list, first = main). A correction that changes nothing is `422 no_change`; `start_entered_at_restore` is never changed (it
  records how the episode was originally entered).
- Times: start < end, neither in the future (`episode_time_in_future`, `end_before_start`); no overlap with another episode of the
  same equipment, an open neighbour included (`episode_overlap`; touching is fine; the older episode has priority). An OPEN episode
  can only have its start corrected (`episode_open_cannot_close`: closing belongs to a restoring report); a closed episode is
  never reopened here (`episode_reopen_not_allowed`; reopening, MANAGEMENT only, is scheduled before the pilot).
- COVERAGE GUARD: an episode keeps covering the work session of every report attached to it (a report is never thrown out).
  A correction is accepted when every attached session stays inside the new times, so an episode can be extended and later
  shortened back as far as its reports allow; otherwise `422 episode_excludes_reports` lists ALL the reports (number, session,
  person-minutes, `START`/`END`) and nothing is written. Initially the boundaries equal the session boundaries of the opening and
  closing reports, so until report editing (`7d`) exists extending is what is possible in practice. Proposing corrections of those
  reports (shorter sessions and person-minutes) or turning one into a Monitoring report must be designed together with `7d`.
  The same containment holds at report creation (Supervisor's rule, 2026-12-20: reports on a failure lie inside its episode, only
  the episode is widened): a SESSION or RESTORE report whose session starts before the episode is `422
  report_starts_before_episode` (a failure may have begun earlier than the opening report: MANAGEMENT widens the episode, the
  report keeps its real time), and a RESTORE that would end before an attached session is `422 end_before_attached_session`
  (no timestamp in the answer: it may come from a report the caller cannot read). CodeRabbit, PR #38.
- Rollout: an instance older than this sub-phase accepts closing reports without these checks, so after a start has been corrected
  never let it write again (the rule of `Rb` and `redesign-lists` extends to this version); otherwise a closing report could end
  before its opening report's session and a successor episode could occupy the gap.
- Chips: validated like report creation (`episode_tags.resolve`): 1..3, causes always required, actions only on a closed episode.
  Items already on the episode stay valid when deactivated since, so one chip can be corrected without dropping another; a NEW
  item must be active and in scope.
- The response is the snapshot this request wrote (built before the locks are released), not a later re-read.
- Audit: `failure_episode.correct` with `reason`, `changed`, and `before`/`after` (times, chips, downtime on operating hours,
  `null` while open); no people or labor data.
- Lock order: equipment (`FOR UPDATE`) -> episode (`FOR UPDATE`) -> chip list items (`FOR SHARE`, id order); the draft is never
  locked. FAILURE report creation takes the equipment lock first too, so a correction and an open/restore of the same equipment
  are serialised and no lock on other episodes is needed for the overlap check.
- Tests: `tests/test_episode_corrections.py` (SQLite, 20) and `tests/postgres/test_episode_corrections_pg.py` (held equipment
  lock, held item lock, parallel stale forms, a correction racing a restore). Mutation-checked: coverage guard, overlap,
  stale stamp, kept-chip exemption, closing an open episode, equipment lock, stamp bump, future start, future end, no-change
  and tags on an open episode each fail the intended test.

## Failure summary (`redesign-failure-summary`)

Read only, nothing stored or copied; every figure is derived from the episode and its reports. Code: `app/services/failure_summary.py`,
`app/api/failure_summary.py`, `app/schemas/failure_summary.py`. Capability `report.view` (every role; the data a caller gets is decided in the queries).

* **Endpoints.** `GET /failure-summary/stopped` (open episodes the viewer may see, oldest first, at most 200: equipment, group, start, main chips, «until now» downtime, the opening report when the viewer may see it); `GET /failure-summary/episodes/{id}` (one episode in full); `GET /failure-summary/equipment/{id}` (`state` `STOPPED`/`OK`, the open episode in full and the last 5 closed ones without their reports). An episode or equipment the viewer may not see is `404` (`episode_not_found`, `equipment_not_found`), the same answer as for a missing one.
* **Scope.** An episode is visible like a report: `report.view` against `failure_episodes.group_id` (the frozen group). The equipment page additionally needs the equipment itself in scope (`equipment.view`, current group). The reports under an episode are filtered with the SAME rule as the reports list; `reports_complete` is `false` when the episode has active reports the viewer cannot see (for example after an equipment move). Soft-deleted reports are neither shown nor counted.
* **Labor.** Each report row is the reports-list item (`my_minutes`; `total_minutes` and `people_count` only where `can_see_all_labor`). The summary carries NO participant rows or names; a report row carries its creator exactly as the reports list does. `my_minutes_total` is the viewer's own share. `person_minutes_total` exists only when the viewer sees every report of the episode AND all of its labor rows; otherwise `null` (a partial sum would mislead and would reveal the size of hidden work). A USER therefore gets a total only for an episode whose reports he created entirely.
* **Open episodes (Supervisor, 2026-12-20).** `downtime_so_far_minutes` runs up to now (display only; label it «تا اکنون»). `counted_downtime_minutes` stops at `stats_cutoff` = midnight (start of today) in `Asia/Tehran`, because a report written today may still close the episode; an episode that began today counts 0. Statistics must use `counted_downtime_minutes` for an open episode and `downtime_minutes` for a closed one (the two are equal). Both are measured on operating hours (`redesign-downtime`).
* **Chips** are returned in their stored order (first = main) with the CURRENT name of the list item.
* **Not built here.** The screens (`redesign-form` and later), the statistics that consume `counted_downtime_minutes` (Phase 8), the display of an open episode in KPIs beyond the rule above.
* **Consistency and hidden episodes.** The reads behind one summary are NOT one snapshot. The service guards only against two torn states: it compares each episode's end and its number of active reports before and after the build and rebuilds up to three times. Other data (participant minutes, a report's group, chip rows) can still change between the reads; the response is a consistent-enough display, not a certified snapshot. The equipment page reads the closed history with the visibility filter applied BEFORE the limit of five (so newer invisible episodes never hide older visible ones) and then, separately, whether any episode is open; `state` is `STOPPED` for any open episode, and an open episode of a group the viewer cannot see gives `open_episode: null`. The compact entries of `recent_closed` carry `null` for the four fields that were not computed.

### Overlap mark (`redesign-notice`)
`reports[].overlaps_with` of the episode summary (and of the open episode in the equipment state): earlier-submitted reports of the same episode whose session intervals intersect this one. Only the later-submitted report (higher id) is marked; touching is not overlap; a report without an end is left out. It means «to be checked», not an error. Computed on read, nothing stored. Given to EXPERT (own groups), MANAGEMENT and AUDITOR; `null` for a USER whatever the data is, his own reports included. It only compares reports the viewer may see.
- `GET /failure-summary/equipment/{id}` also returns `report_count` (active reports the viewer may see) and `closed_count` (all closed episodes he may see, not only the 5 recent ones).

## Follow-up (redesign-followup)

- `followup_mode` of the type decides: `REQUIRED` always asks; `OPTIONAL` asks when the request (and draft key) `needs_followup`
  is true; `NONE` refuses it (`422 followup_not_allowed`). Stored as `reports.followup_requested`.
- `PUT /reports/{id}/followup` `{"done": bool}`: `EXPERT` of the report's group and `MANAGEMENT` (`report.followup`). Hidden or
  missing report `404`; other roles `403`; report without a request `409 followup_not_requested`. Independent of edit window and
  lock. Setting the current state changes nothing. Audit: `report.followup_done` / `report.followup_undone` (the latter keeps the
  previous marker and time).
- Migration `c7f2a9d4e610` flags existing material requests. Its downgrade refuses while marks or optional requests exist.
- Deploy backend and frontend together and refresh open tabs (new draft key).
- Never let a backend from before this migration write to an upgraded database (rollback included): its material requests
  would be saved without the request. If it happened, flag them again:
  `UPDATE reports SET followup_requested = true WHERE NOT followup_requested AND report_type_id IN
  (SELECT id FROM report_types WHERE followup_mode = 'REQUIRED');`

## Monitoring and stops (2026-12-30)

`TOPIC` is server-dated like a material request (client times ignored; a colleague sees the day only). The report-types page is MANAGEMENT only in the web app.

A timed `MONITORING` overlapping any stop of the report's group is `409 monitoring_in_stop` (touching allowed). A date-only one on or after the start day of an open stop is `409 monitoring_confirm_stopped` until sent with `confirm_stopped: true`. Monitoring labor is never stop labor; statistics keep it apart from maintenance wrench time.

## Cause editing (`kpi-cause-edit`, Phase 8)

The one exception to «corrections are MANAGEMENT only». No migration.

- **Who:** open stop: whoever may file work on it (`report.create` on the equipment's current group, equipment active). Closed stop: capability `failure_causes.edit_closed` on the stop's frozen group (its `EXPERT`, `MANAGEMENT`). `AUDITOR`: never. Times stay `MANAGEMENT` only; actions are unchanged.
- **Stop page:** `PUT /failure-episodes/{id}/causes` with `causes` (the whole new list, 1–3, first = main) and `expected_causes` (what the author saw). `409 failure_causes_changed` if they differ; `422 no_change`, `failure_cause_required`; `403` if the stop is visible but not editable, else `404`. The episode summary has `can_edit_causes`.
- **Restore report:** `failure_causes` plus `expected_failure_causes` change the causes in the report's own transaction (a stale view files nothing). Without `expected_failure_causes`, causes on a restore are refused as before. Drafts keep both.
- **Items:** those already on the stop stay usable when deactivated. A new one must be active and in scope: the group of a closed stop; for an open stop also the equipment's current group (moved equipment takes all-groups items only).
- **Audit:** `failure_episode.causes` (actor, before, after, `report_id` for a restore). The stop's `updated_at` moves, so an older correction form gets `409`.

- **Pickers:** the episode summary and `failure-state` return `cause_group_id` (the group whose own items may be newly chosen; `null` = all-groups only, i.e. an open stop on moved equipment). Both cause pickers offer only what the server accepts.
- **Form:** putting the choice back to what the stop had sends no cause change.
