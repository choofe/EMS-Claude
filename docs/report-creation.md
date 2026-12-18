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
* Not in `Ra` (later letters): failure episodes and `episode_id`, the stopped/restored rules, optional description per kind, parts lines, the follow-up flag itself, the form UI.

## Numbering and concurrency
One transaction, fixed lock order: equipment (`FOR SHARE`) → report type (`FOR SHARE`, so a concurrent `is_failure` freeze serialises with us) → group (`FOR SHARE`, general reports only) → draft (`FOR UPDATE`) → `report_sequences` (`INSERT … ON CONFLICT DO NOTHING`, then `UPDATE … SET last_number = last_number+1 RETURNING`) → inserts → audit → commit.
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
`tests/test_report_creation.py`, `tests/test_quick_add.py` and `tests/test_favorite_people.py` (SQLite) and `tests/postgres/test_report_creation_pg.py` (+ `test_favorite_people_pg.py`: parallel stars respect the quota, duplicates and star/unstar races end consistent, constraints exist in the migrated schema) (10, real concurrency: 40 parallel creates → numbers 1..40 exactly; failures burn no number; 8 parallel submits of one draft → 1 report; parallel draft creates respect the limit; stale saves never overwrite; creation waits for an in-flight equipment move). Mutation-checked: removing equipment scope, participant filter, draft ownership (read and submit), future check, duplicate check, draft consumption, limit, version check, sequence row lock, equipment `FOR SHARE`, draft row lock, user-row lock, and the labor-mode / equipment-required / group-scope / group-mismatch / inactive-group / `is_general` rules each makes a test fail.

## Future (not built)
- Report types restricted per group (needs a `report_type_groups` mapping + admin UI); today all active types are offered to everyone.
- Phase 7 must handle `equipment_id IS NULL` in report detail/lists and add the "general" tag/filter (`is_general`).
- Idempotency key for API clients that submit without a draft (the web UI always submits from a draft, creating one first if needed).
