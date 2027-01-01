# EMS — Handoff (updated 2027-01-01, after `kpi-cause-edit` was accepted; REPLACES all earlier versions)

Public copy: private notes, the open security register and demo-deployment notes are left out.

Equipment Maintenance Reporting System. The Master Prompt (kept next to this file) is the governing document; this Handoff is the newer authority for progress, status and later decisions. Git is the source of truth for code. Repo: https://github.com/choofe/EMS-Claude (public). You are the AI software team; Amin is the Supervisor with final authority. Build histories and review triage were removed on purpose (Amin keeps the older Handoffs; technical records are in `docs/`).

## 1. Status (verify with `git ls-remote` before relying on it)
- **`kpi-cause-edit` (Phase 8, sub-phase 1) ACCEPTED by Amin, merged and tagged on 2027-01-01:** PR #68, head `1c3bbc5`, merge commit `064c082` into `phase8` (tree equals the head), annotated tag `kpi-cause-edit-accepted`. CI of `1c3bbc5`: SQLite 910, PostgreSQL 174, frontend 540 (229 + 311), build OK. Manual browser test: NOT TESTED (the independent reviewer asked for it before acceptance; Amin accepted without it; it belongs to the one UI check at the end of Phase 8).
- Review record of PR #68: an independent blind review (no HIGH or CRITICAL; F-01 to F-04) and CodeRabbit (two minor), all handled in `1c3bbc5`. The reviewer then recommended acceptance after two checks: a two-restores race test (run by Claude on `1c3bbc5`, 5 times, PASS, NOT committed) and the manual test above. F-01's claimed `422` did not reproduce; the real effect was a needless `409`.
- **Phase 8 design APPROVED by Amin (2026-12-31).** Rules: Section 3 «Phase 8». Full design: `docs/phase8-design.md` on `phase8` (also `EMS_Phase8_Design` in Project knowledge until Phase 8 ends).
- **The reports redesign is merged into `phase7` and closed by Amin (2026-12-31):** PR #67, merge commit `6bc3aae` (tree equals `abb1663`), annotated tag `reports-redesign-accepted`. Branches: `phase8` = `064c082`, `phase7` = `6bc3aae`, `phase-reports-redesign` = `abb1663` (`00bf342` plus a docs-only sync commit), `main` = `e4d94e6` (Phase 6, tag `phase6-accepted`, which itself points to `e4c109a`); verified with `git ls-remote` on 2026-12-31.
- CI of `6bc3aae` (phase7): SQLite 889, PostgreSQL 164, frontend 531 (229 + 302), build OK. Manual test: NOT TESTED.
- **PR #65 `redesign-session-switch` ACCEPTED, merged and tagged on 2026-12-31.** Amin authorised closing it if Claude judged the remaining review items not severe, and deferred them at Claude's discretion. Amin's manual test on his system: not reported (NOT TESTED).
- `deploy-dry-run` = `f90853d` (PR #66, verified 2026-12-30): holds PR #65 only up to `8cff8ab`, NOT the accepted state.
- **PR #64 `redesign-kinds-refine` ACCEPTED by Amin on 2026-12-30, merged and tagged** (see Section 3).
- **PR #63 `redesign-time-input` ACCEPTED by Amin on 2026-12-29, merged and tagged.** It holds short time typing and, added after his test, the requests of a stop (see Section 3). Earlier the same day: `redesign-request-links` (PR #60) and `-compose` (PR #61). Browser checks of #53–#63: NOT TESTED by Claude.
- Phases 0–6 are in `main`. In `phase7`: `7a`, `7b`, the personnel phase (`Pa`–`Pm`), `7c`, the reports redesign. Not in `main` yet.
- Accepted in `phase-reports-redesign`: `Ra`, `Rb`, `redesign-lists`, `-downtime`, `-corrections`, `-failure-summary`, `-visibility`, `-failure-screens`, `-form`, `-form-context`, `-notice`, `-equipment-page`, `-followup`, `-ci`, `-stop-time`, `-report-extras`, `-lists-page`, `-expert-lists`, `-parts-lists`, `-parts-lines`, `-parts-episode`, `-parts-page`, `-blank-draft`, `-parts-form`, `-request-link`, `-request-atomic`, `-request-links`, `-request-compose`, `-time-input`, `-kinds-refine`, `-session-switch` (tags `redesign-…-accepted`).
- Migration head: `f5b8d3c1a927` (on `phase7`; on `main`: `d0b8c4f1a539`). Run `alembic upgrade head` after pulling.
- PR #65 review record: CI of `516c964` passed; CodeRabbit reviewed up to `51d5932` (skipped `516c964`). Three rounds of an independent blind review; `516c964` had a fourth look with the three deferred items of Section 5. Claude ran two-tab scenarios in real Chromium (PASS; not committed, not in CI). Other browsers and real devices: NOT TESTED.
- Stack: FastAPI, async SQLAlchemy 2, Alembic, PostgreSQL 16 (tests also on SQLite), Argon2id, PyJWT; React 18, TypeScript, Vite, MUI (RTL, Vazirmatn), vitest.
- Docs in repo: `auth.md`, `management-api.md`, `frontend.md`, `equipment-import.md`, `report-creation.md`, `report-views.md`, `personnel.md`.


## 2. How we work
- Persian replies, concise, no compliments or filler; honest opinions attributed as Claude's; point out errors in Amin's reasoning; separate facts, assumptions, recommendations, open questions. EVERY English word in `backticks`; the first word of a paragraph, list item, heading or table cell is not English.
- Gate: implementation, tests, docs, review, Amin's acceptance. Never claim a test, merge or deploy without evidence; PASS / FAIL / NOT TESTED / ASSUMED. Mutation-test security and integrity rules.
- Ask only for business, security, permission, architecture or hard-to-change decisions; choose minor details yourself without listing them.
- Branching: `main` → one integration branch per phase → FLAT sub-phases with descriptive names (branch `reports-redesign-<name>`, tag `redesign-<name>-accepted`); serial PRs from the current head, merge commits pinned to the head sha, never rebase; `main` is protected (PR required). A named phase inside `phase7` merges back with a merge commit.
- Size: preference 800 changed lines with tests and docs, hard limit 1,000 with notice; announce the projection before building; split when parts are independent or only one needs independent review. One sub-phase per chat. Stacked second PR only as a rare exception where splitting would harm.
- Testing (since CI): Claude runs only relevant tests while building; full suites run in CI on each PR (`.github/workflows/ci.yml`; counts appear as check annotations). Full suites are left to CI (Amin, 2026-12-30; replaces the local full run): before a push Claude runs only the relevant tests; after a CI failure it reruns only the failing test files, plus the tests of production code the fix touches; Amin pastes CI errors as often as needed. Mutation tests of security and integrity rules stay local (CI does not do them). A green check alone is not enough: read the counts (and read them before a merge). The whole frontend suite may exceed the 300 s sandbox limit: run it by folder. CI log files are on `blob.core.windows.net`, which Claude's sandbox cannot reach (the token is not the problem): when a failure cannot be reproduced, Amin pastes the log. Manual browser testing stays separate. Do not delete or «freeze» tests. Claude does not wait for CI results; Amin requests CodeRabbit himself, then Claude reads both. Commits are authored as `Claude <noreply@anthropic.com>` (set it explicitly; do not copy the author of the last commit).
- Reviews: CodeRabbit only on request; never wait for it. For ONE review of two serial sub-phases: a draft PR from the second branch onto a temporary branch at the old head, never merged (used for #62). Triage each finding against code. State in each PR whether a third independent AI review is warranted (expected for `7d`, `7f`, authentication changes); Amin decides. Draft-related findings: fix what can record wrong data or mislead; defer what only forces retyping.
- Independent design advisor (ChatGPT) is an input only; authentication, visibility, editing/concurrency, migrations and deletion are designed by Claude.
- Token per session: fine-grained, only this repo, short expiry; `Contents`, `Pull requests` (and `Workflows` when CI files change) read/write; `Actions` read optional. Never store it; use a one-off header; remind Amin to revoke it.
- Closing routine: triage review → re-read head sha → Amin's explicit acceptance → pinned merge commit → annotated tag, verify → update Handoff (and Master Prompt only if needed) → remind to revoke token.
- **Handoff rule (Amin, restated 2026-12-27; mandatory):** do NOT write or update the Handoff until Amin says to start closing. It is updated ONCE, after he has accepted the PR and it is merged and tagged, and it must state that acceptance. No interim or repeated Handoff versions. Decisions made during a chat are kept in memory until then. One exception, approved by Amin on 2026-12-27: this version records a design-only chat that had no PR.
- **UI review (Amin, 2026-12-29):** build all the code first; then Amin checks the UI against one general checklist and reports corrections together or in a few rounds. Testing an incomplete UI is confusing for him, so do not ask him for piecemeal browser checks.
- Phase end: sync `docs/` and `README.md`. The public copy leaves out Section 9, the open-items table of the security register and the demo-deployment notes (done so since PR #67; the repository is public).
- Amin states major points and leaves UX details to phase end; priority is a suitable MVP quickly, not perfection. Accepted work is not reopened for polish.
- Dev: laptop with `WSL` and Docker; random `401`/lockout failures → check the clock. Sandbox: install PostgreSQL by `apt-get`, role `ems_user`/`ems_password`, database `ems_test`; a command stops after 300 s; variables do not persist between calls, so export `TEST_DATABASE_URL` in the SAME call, or the PostgreSQL tests are skipped and look green.
- Vocabulary: «اپیزود خرابی» = one failure episode (UI: «توقف»).

## 3. Rules in force

### Core
- Codes: equipment code globally unique, case-insensitive, UPPER (`- . _ /` allowed); usernames lower; group/type codes UPPER. Report number `YY-GROUP-NNN` (Jalali year in `Asia/Tehran`, sequence per group and year, gap-free). UTC storage, Jalali display.
- Roles `USER` («تکنسین کاربر»), `EXPERT`, `MANAGEMENT`, `AUDITOR` («بازرس ارشد», read-only, no mobile numbers). Matrix in `app/core/permissions.py`. Scope always by the report's frozen `group_id`.
- Work hours (Supervisor, 2026-12-25): not «confidential»; hiding others' hours is informal and strategic: do not publish them unless needed (e.g. the copied report text). Access rules below are unchanged.
- Visibility (general rule): a USER sees a COLLEAGUE's report restricted (number, type, group, equipment, start, creator, description; no end, creation time, lock, minutes, people count, «edited»; no sorting by creation time); own participant row as a footnote; own reports complete; other roles unchanged. A colleague's `MATERIAL_REQUEST` shows its DAY only (its time is its creation time). Follow-up state, marker and time are visible to every viewer.
- Labor: own minutes are own data; others' never shown to a USER. Phase 8 labor panel: non-member-group hours as group, equipment code, type only; three figures (member, non-member, total); USER window ≤ 60 days.
- Editing (`7d`): USER own reports within `REPORT_EDIT_WINDOW_HOURS`, equipment only within 60 minutes (setting); EXPERT own groups unlimited; MANAGEMENT any; `version`, `last_edited_by/at`, `409` on stale; full history only MANAGEMENT/AUDITOR. Equipment of a general report only from its group; wrong group = soft delete and recreate. No hard delete (except unreferenced people on import cancel, drafts). Lock is manual, MANAGEMENT, with reason.
- Passwords: min 8, common list; MANAGEMENT/AUDITOR own password ≥ 10 with upper, lower, digit, symbol.
- Phase 6: one server draft per user plus local copy; one submission = one report (`client_request_id`); types carry `labor_mode`, `equipment_mode`, `help_fa`; general reports; one participant-eligibility function; quick-add and favorites.
- Personnel (`docs/personnel.md`): one `users` table with optional login; `personnel_code` 1–9999 unique; `mobile` visible only to MANAGEMENT, never in audit/exports; import ≤ 200 rows; default administrator and emergency reset by environment variables.

### Authentication (`7c`, `docs/auth.md`)
- Lock order: EVERY operation touching refresh tokens takes the USER row lock first, token rows after.
- `users.token_version` ends all sessions of a user; concurrent sessions are allowed.
- Deployment: never run old and new instances together; rollback needs a wait or a `JWT_SECRET_KEY` change.

### Sessions in one browser (`redesign-session-switch`, PR #65, `docs/auth.md`; frontend only, no migration)
- A tab left open must never act as, or show, another account. Only the cookie owner's user id is kept in `localStorage` (`ems.sessionUser`, `0` = signed out); it is coordination data, never authorization.
- A tab whose account changed is replaced by a message with one button to the start page: it sends nothing (drafts included) and writes no local copy; what was typed after the change is discarded (Amin). The signed-in name is shown beside the account button.
- **Web Locks AND a secure context are required (Amin, 2026-12-30): otherwise the app is blocked; no fallback or recovery path.** Login, refresh, password change and logout run under one lock, held until the owner is committed. So HTTPS is mandatory (`localhost` counts); Chrome/Edge 69+, Firefox 96+, Safari 15.4+. A phone on a LAN address over HTTP is blocked, and an intranet host needs HTTPS.
- Unreadable or unwritable storage blocks the app. After a sign-out only an explicit sign-in opens a session again. A request whose tab changed accounts is neither renewed nor repeated. A successful answer without a token and user id marks the browser signed out.
- Guarantee: no NEW request after a detected change; a request already sent completes under the account that sent it.

### Reports redesign as built (`docs/report-creation.md`)
- Built-in kinds `FAILURE` «خرابی», `MONITORING` «پایش» (labor required), `MATERIAL_REQUEST` «درخواست متریال» (follow-up required), `TOPIC` «موضوعی»; not deactivatable, only help text editable. Amin deactivates old types before deployment. `TOPIC` and `MATERIAL_REQUEST` are NOT merged (decided).
- `ended_at`, `time_unknown` (date-only Monitoring stored at 08:00); person minutes not above session length.
- Episodes: one OPEN per equipment (database index), no overlap (touching allowed), start/end live only on the episode. Roles of reports: `OPEN`, `SESSION`, `RESTORE`, `INSTANT` (restored on the spot). Client sends `failure_outcome` and `expected_episode_id`; stale = `409`. A SESSION/RESTORE report may not start before the episode; a restore may not end before an attached session.
- Opening report: either «فقط اعلام توقف» (no end, no people) or a work report (end and ≥ 1 participant). All other failure reports need both.
- Chips: causes and restore actions from managed lists (failure types per group or all; actions global), ≤ 3 each, item or «سایر» text ≤ 50; first = main and counts in statistics; rename follows everywhere. Only demo items exist.
- Lock order of creation: equipment → report type → group → draft → episode → chip items → sequence. Corrections: equipment → episode → items, never the draft.
- Corrections (`API` only, MANAGEMENT): times and chips with reason, stale check, both boundaries checked, attached reports must stay inside, no reopen, audited with downtime. Causes have a wider editing rule (Phase 8, built; see «Cause editing»).
- Downtime: operating hours 08:00–24:00 every day (16 h; settings; a stored setting row overrides the default; changing them recomputes history). Short-failure hint `FAILURE_ADVISORY_MINUTES` = 20 (advice only). Open episodes show «تا اکنون» in lists; statistics count them only to the end of the previous Tehran day.
- Failure summary and screens: stopped list, episode page, equipment page (`/equipment/:id`, stopped chip and filter, last 5 closed stops, visibility-scoped counts). No participant rows; total person-minutes only for a viewer who sees all reports and labor. Overlap mark: on the later-submitted report, EXPERT/MANAGEMENT/AUDITOR only; a USER gets nothing.
- Form: opened from an episode, the equipment is locked. A stopped equipment shows the running stop.
- Lists (`/lists`, PR #50 and #51): failure types and restore actions. Failure types: MANAGEMENT all; EXPERT add, rename, activate/deactivate, delete (unreferenced) for items of own groups (`failure_types.edit`); all-groups items `403`, other groups' `404`; scope checked before the row lock. Restore actions: common to all groups, MANAGEMENT only (the API still accepts a group; the page does not offer it). AUDITOR read-only. Names are unique inside a group and among all-groups items, and a group name may not repeat an all-groups name or the reverse (advisory lock); two groups may share a name. To make a common item of a name a group already has, rename the group item first.
- Follow-up: `REQUIRED`/`OPTIONAL` (`needs_followup`)/`NONE`; `PUT /reports/{id}/followup` by EXPERT of the group or MANAGEMENT; independent of lock and edit window; audited.
- Deployment: deploy AND roll back backend and frontend together, refresh open tabs, never let an older backend write to an upgraded database. An older page filing a draft with an earlier stop start drops it (recorded from the work start).
- Stop start (`redesign-stop-time`): `stop_started_at` only from a report that opens a stop with work (`OPEN`, `INSTANT`); strictly before the work start; no overlap with the previous episode; nothing preselected; confirmation above 24 h is client-side only. No migration. Correcting it is MANAGEMENT, `API` only (no screen yet).
- Stop screens: «مدت خرابی» (recorded start to restore or now; a day = 24 h) and «توقف در ساعت کاری» (a day = one operating day, `operating_day_minutes`), shown as days and whole hours rounded down, «کمتر از یک ساعت» below one (Amin, 2026-12-28; e.g. 18 h downtime = 1 day 2 h, 28 h failure = 1 day 4 h). Display only; statistics use exact minutes.
- Overlap mark: warning icon beside the report number, text on hover, focus or click.

- Report extras (`docs/report-views.md`): `GET /reports/{id}` returns `failure` (chips scoped by the episode's frozen group, actions only for `RESTORE`/`INSTANT`); help table of the four situations (stand-in for the infographic); report type chips coloured by built-in kind.
- **Copy text (Supervisor, 2026-12-29; replaces the earlier content):** `تاریخ ساعت` / `کد تجهیز` / `شرح فعالیت` / `ساعت و نفرات` / `[قطعات مصرفی]` / `وضعیت تجهیز بعد از کار` / `[قطعات درخواستی]`. NO report number and NO type name (also no creator, causes or actions; Claude's reading of the format, accepted with the PR). Start time and duration only, no end (e.g. start 18:00, «۱/۵ ساعت»); a restricted viewer gets no duration. People and time optional, off by default, only rows the viewer may see, no warning. Requested parts: lines of linked requests whose follow-up is not done; with several requests, grouped under each requester's name ONCE, his listed parts added up per part and unit with «در X درخواست»; «سایر» lines as written (Amin, 2026-12-29; replaces «never summed»).

- Material request on a stop (`redesign-parts-episode`, `docs/report-creation.md`; «درخواست قطعه» and «درخواست متریال» are the same kind): the kind takes an OPTIONAL equipment. The SERVER dates it (Supervisor, 2026-12-26): client `event_datetime`, `ended_at`, `time_unknown` are ignored; no later editing may change it. Naming an equipment with an OPEN stop links it (`episode_role = REQUEST`); otherwise it is an ordinary report and is never linked later. Optional `expected_episode_id` (episode page button) gives `409 failure_state_changed` if that stop is no longer open. A request is listed under the episode but is not a work session: excluded from corrections, the restore check and person-minutes; no `failure` block in the detail. Every future reader of episode sessions must skip `REQUEST`.
- Units and parts, lists only (`redesign-parts-lists`, `docs/management-api.md`): tables `units`, `parts` (`group_id` NULL = general); capability `parts.edit`. Units: MANAGEMENT only; a unit a part references cannot be renamed or deleted, only deactivated. Parts: MANAGEMENT all; EXPERT own groups, and only ADD to general (general `403`, other groups `404`). Names unique per group and against general; groups may repeat each other. `GET /parts?group_id&source=all|group|general&q`; `GET /parts/similar` searches every group and returns only name, group id and code, unit name, active flag. No UI yet. No units or parts are seeded.
- Part lines and merge (`redesign-parts-lines`, `docs/report-creation.md`, `docs/management-api.md`): table `report_parts`; `part_lines` on creation, drafts (quantity as text), detail and report list/equipment history, restricted rows included with their notes; the stop screens return `null`. At most 30 lines; `part_id` or `other_name`; `unit_id` always sent and must equal the part's unit (`part_unit_changed`); quantity > 0, ≤ 1,000,000, 2 decimals; note ≤ 200. All kinds except `TOPIC`, none on «فقط اعلام توقف»; on material requests they mean «needed». Lines keep their unit; statistics group by part AND unit. A used part cannot be deleted (`part_in_use`); unit usage counts lines.
- Merge into general (MANAGEMENT only): `GET /parts/merge-preview`, then `POST /parts` with exactly those `merge_part_ids` (`part_merge_required` / `part_merge_stale`); lines move, group parts (inactive too) are deleted, one transaction, audited, irreversible. «سایر» lines are not moved. Renaming a general part to a group name is still refused. Lock order: group parts, unit, name; only locked parts are absorbed.

- Parts and units page (`redesign-parts-page`, PR #55, frontend only): tabs on `/lists` (MANAGEMENT writes; EXPERT own groups and add to general; AUDITOR read only), similar-name hint, merge preview and confirmation.
- Empty drafts (`redesign-blank-draft`, PR #56, frontend only): a form with no description and fewer than three people gets no local copy and no new server draft; a stored one like it is dropped, whatever else was chosen.

- Part lines in the form (`redesign-parts-form`, PR #57, `docs/report-creation.md`; Amin's decisions of 2026-12-27):
  - Consumption («قطعات مصرفی») only in failure work reports, never mandatory. `MATERIAL_REQUEST` needs ≥ 1 line (UI and server, `part_lines_required`). `TOPIC` lines optional, and then it always enters follow-up. None on `MONITORING` or «فقط اعلام توقف». Manager-created types: optional.
  - One button «افزودن قطعه»; each row has one name box suggesting listed parts; unmatched text is «سایر», a name typed in full picks the listed part. A unit change on a listed part drops the quantity.
  - A material request shows no date boxes. «درخواست قطعه» on an open stop page; the stop is kept in the draft and a closed one gives `409`, then the form reloads the stop and says so.
  - Lines and their notes are visible to everyone who sees the report; the copied text ends with the lines, without notes. Three or more named lines keep a draft.
  - Migration `e4a7c2b9d610` seeds units: عدد، بسته، متر، سانتی‌متر، متر مربع، لیتر، کیلوگرم، گرم.

- Request made from a report (`redesign-request-link`, PR #58, BACKEND only; `docs/report-creation.md`):
  - `reports.source_report_id`, written once; composite FK `(source_report_id, group_id)` so both ends share a group; guarded downgrade.
  - `POST /reports` of `MATERIAL_REQUEST` takes `source_report_id`; equipment, group and stop come from the source; a contradicting client value is `422`.
  - Sources: `TOPIC`; `FAILURE` `OPEN` with work and `SESSION` only while THAT stop is open. A colleague's report may be a source. No limit on requests per source, no duplicate detection.
  - Equipment moved after the source: the SOURCE group files the request there; the new group does not see the source. A topic source never joins another group's stop. Inactive equipment or source group is refused.
  - Report detail returns `source`, `requests` (`id`, number, `followup_done`), `can_request`. Drafts store `source_report_id` (the web form does not read it yet).
  - One kind, one purpose: part lines only on failure work reports (consumed) and material requests (needed). `TOPIC` and manager-created types take none (replaces the PR #57 rule); stored lines stay readable.
  - Screens: see «Request screens» below.

- Request filed with its base report (`redesign-request-atomic`, PR #59, BACKEND only; `docs/report-creation.md`):
  - `POST /reports` takes `attached_request: {description, part_lines}`; one transaction, both or neither, no burnt number. Answer and retry carry `attached_request: {id, report_number}`.
  - Base: `TOPIC`, or `FAILURE` `OPEN` with work / `SESSION`; otherwise `422 source_not_eligible`. Equipment, group, stop and server time come from the base; a request never joins another group's stop.
  - Domain errors of the request carry `in_request: true`; schema errors name `attached_request` in `loc`. Drafts keep `attached_request`. No migration.
  - A restricted viewer gets the day only (`event_datetime` 08:00 Tehran, `time_unknown: true`) of EVERY colleague's material request; date filters, sort, cursor and the episode page order use the same value (`app/services/report_time.py`). Every new output of a request's time (the `requests` list, export) must apply it.

- **Request screens (`redesign-request-links`, PR #60):**
  - Report page: «درخواست قطعه» button when `can_request`; links in both directions. `requests` returns `id`, number, `followup_done`, `creator`, `event_datetime` (day only, for EVERY viewer) and `part_lines`.
  - `/reports/new?source=<id>`: kind, equipment and group come from the source; «حذف ارتباط» turns it into an ordinary request. Drafts keep `source_report_id`. A form that already holds something is never overwritten.
  - Backend: NO request, direct or from a topic, joins a stop of another group after an equipment move; a direct request naming that stop gets `409 failure_state_changed` with no id. (Closes the point that was «accepted for now».)
- **Request composed inside its base report (`redesign-request-compose`, PR #61, frontend):**
  - «افزودن درخواست قطعه» on a topic, or on failure work whose stop stays open. Change of base shows a banner; a base that cannot carry it keeps the content and asks at submit whether to file without it; deleting asks first.
  - Drafts and the device copy keep `attached_request`; success shows both numbers; errors of the request are prefixed «در درخواست قطعه»; part lines an old draft holds on a kind that takes none are named in a warning.
  - Review fixes: a draft with a source and no group takes the source's group; a late source prefill replaces nothing already chosen.
  - Still in force: no request from a failure report after its stop closed (a later «رفع موقت» design may allow one on the restore report); standalone requests and the stop-page button stay; a request need not be a purchasing document.

- **Time typing (`redesign-time-input`, PR #63):** `10` = 10:00; `10.5`, `10/5`, `10,5` = 10:30; two digits after a separator are minutes; one digit only `5`, never after `:`. The box becomes `HH:MM` when left; decimal keypad.
- **Requests of a stop (PR #63, Amin 2026-12-29; `docs/report-views.md`):**
  - Stop page button «دیدن درخواست‌های قطعه» (hidden when there is none): `GET /failure-summary/episodes/{id}/requests`; listed parts added up per part and unit with the number of requests, followed-up ones included and marked; «سایر» never added up. Purpose: check before filing a duplicate.
  - A request on a colleague's FAILURE report starts from the stop page (description dialog, or the report page reached from it). The report page reached any other way hides the button and links «صفحهٔ توقف». All roles. Screen rule only; server permission unchanged.
  - The button stays: on one's own report, on a TOPIC (it has no stop page; Claude's choice, told to Amin before acceptance), and when the viewer cannot see the stop (equipment moved).
  - Report detail `failure.episode_id` (null when the stop is not visible).

### Kinds refine (`redesign-kinds-refine`, PR #64; Amin's decisions of 2026-12-29/30)
- Principle: `MONITORING` is meaningless on a stopped equipment except a visual inspection or a test without real work; its time is never work on a stop, and its labor is a separate statistic from maintenance `wrench time` (binds Phase 8).
- Timed `MONITORING` overlapping any stop, open or closed, of the report's group: `409 monitoring_in_stop` (touching allowed). Date-only on or after the start day of an OPEN stop: `409 monitoring_confirm_stopped` until `confirm_stopped: true` (warning, default «بازگشت», says the hours count as monitoring, not stop work). Date-only otherwise: accepted. A failure report is never refused because of a monitoring.
- `TOPIC` is server-dated like a material request (client times ignored, no end field); a colleague `USER` sees its day only.
- Failure choices: «شروع توقف جدید», «رفع خرابی در همین گزارش», «ادامه کار روی خرابی موجود», «رفع خرابی و راه‌اندازی تجهیز». Keeping equipment moving during a stop is real work (a session), not monitoring.
- Help: the text table plus «راهنمای بیشتر (گرافیکی)» (`FailureGuide.tsx`, no images; this replaces the infographic asset).
- Report types: no menu entry, no «نوع جدید» button; the page is MANAGEMENT only in the web app, reached from a card on the settings page. The API is unchanged (MANAGEMENT could still create a type). Existing types are never deleted. Any future type is system-defined with its own rules; no `PM` type now.

### Phase 8 (design approved 2026-12-31; only `kpi-cause-edit` is built)
- **Scope:** analytics dashboard, work-hour panel, failure-cause editing, per-group separation, synthetic demo data. NOT in it: `PM` report, `CM/PM` ratio, export (Phase 9), operating-schedule fix, attendance percentage.
- **Every report is separable by group** (frozen `group_id` of report and stop): all allowed groups or one. A helper's hours count for the group that owns the report. Vital to Amin.
- **Access:** `USER` no failure/activity dashboard, only own hour panel (window ≤ 60 days; member, non-member, total; non-member group as group, equipment code, type) and counts of own reports; `EXPERT` own groups, separate or combined (a person's hours only from those groups, say so on screen); `MANAGEMENT` all; `AUDITOR` all, read-only. Enforced in queries.
- **Failure state:** failures over time (stops, by start); mean and median stop-to-restore (operating hours, closed stops, by end); open stops and oldest age; availability and `MTBF`, both labelled «آزمایشی»: total operating time = active equipment in scope × operating hours in the window; availability = (total − downtime) / total; `MTBF` = (total − downtime) / failures. Open stops count to the end of the previous day, and the window of these two ends there too.
- **Work session** = a failure report linked to a stop with an end and ≥ 1 participant (not «فقط اعلام توقف», not `REQUEST`).
- **Failure analysis:** top 5/10 equipment by stops; main cause frequency; average sessions per CLOSED stop; share of closed stops with exactly one session; top 3/5 stops by sessions (link to the stop page).
- **Activities:** report counts by kind (failure, monitoring, topic, material request, other = old types) and total; repair sessions; top 3/5 equipment by requested part LINES (not requests; «سایر» counted; no-equipment requests excluded).
- **Hours:** total, group, person; split failure, monitoring, other; monitoring never merged into repair hours. Note on screen that periodic service is not included.
- **Group comparison:** bar charts, one per metric (report count, failures per equipment, availability, mean downtime, hours); default the 3 groups with most reports, option all. `MANAGEMENT`, `AUDITOR`, and `EXPERT` with ≥ 2 groups (own only).
- **Time:** Jalali day/month boundaries in `Asia/Tehran`; counts and hours daily, monthly, yearly; averages monthly only. Every metric has a help button (definition, formula, date basis); zero denominator shows a dash; sample size beside averages.
- **Cause editing, BUILT** (`kpi-cause-edit`; `docs/report-creation.md`; no migration). Exception to «corrections are MANAGEMENT only»; stop times stay MANAGEMENT only, actions unchanged.
  - Open stop: whoever may file work on it (`report.create` on the equipment's CURRENT group, equipment active). Closed stop: capability `failure_causes.edit_closed` on the stop's frozen group (its `EXPERT`, MANAGEMENT). `AUDITOR` never.
  - `PUT /failure-episodes/{id}/causes` with `causes` and `expected_causes`; `409 failure_causes_changed`, `422 no_change`. A restore report may change them (`failure_causes` + `expected_failure_causes`) in its own transaction. Audit `failure_episode.causes`; no reason.
  - Edge cases (Claude's choice, told to Amin before acceptance): after an equipment move during a stop only the new group may change causes while it is open, with all-groups items only (`cause_group_id` = null), and sees the current ones; on inactive equipment nobody changes an open stop's causes this way (MANAGEMENT has the correction `API`).
  - UI: «تغییر عامل» on the stop page; current causes in the restore form; putting the choice back sends nothing.
- **Technical:** light `kpi` package (one function per metric, one registry for title, unit, formula, access), computed on read, no generic engine, no new chart library, no migration expected. `/dashboard` tabs: failure state, failure analysis, activities, hours. Demo data by a repeatable script written by Claude that follows the application rules and never runs on real data (not by another AI).
- **Sub-phases** (from `phase8`; one per chat; lines are estimates with tests): 1 `kpi-cause-edit` DONE (998 changed lines incl. review fixes; also added `docs/phase8-design.md`, synced `docs/`); 2 `kpi-failures` (backend) 700–800; 3 `kpi-activity-labor` (backend) 700–800; 4 `kpi-failure-screens` 600–800; 5 `kpi-activity-screens` (with group comparison and `USER` panel) 800–1100, split if above 1,000; 6 `kpi-demo-data` 300–400. Total about 3,500–4,500.
- **Acceptance:** each metric tested on hand-computed data (SQLite and PostgreSQL); negative tests for cross-group and colleague-hour leaks with mutation tests; group figures (counts, hours) add up to the total; Jalali month edge, night stop, open stop, zero denominator; cause change visible in statistics and audit; Amin's manual UI check once at the end.
- **Known limits:** one global operating schedule; equipment added mid-window or moved between groups slightly distorts the denominator; the recorded cause may be a symptom; comparing groups is not a direct productivity measure.

### Approved, NOT built
- **Operating schedule per group and equipment (after `MVP-1`, BEFORE the pilot; Amin):** group option 16 h, 24 h or a manual number; equipment inherits it, exceptions set in equipment management (e.g. diesel generators, about 5 h a day). To design: which hours a manual number means, and keeping history (Claude recommends copying the schedule onto each stop when it opens; this needs a migration).
- **`PM` report (on hold, to decide later; replaces «no `PM` type now» as the recorded design):** equipment; status done, partly, not done; ≤ 3 reasons unless done; participants with individual time; optional description; several equipment in one report only for work of one day; user enters planned and execution dates (default equal), 2 or more days early or late needs a reason (need not certain). Reason: little benefit, `CM/PM` obtainable from the CMMS and EMS.
- **Attendance share (idea, after `MVP`):** HR `CSV`/Excel of presence hours matched by personnel code. Claude confirmed it is feasible (about 600–900 lines, estimate); built only if management asks. Claude recommends the name «سهم ساعت ثبت‌شده از ساعت حضور», not «درصد فعالیت», daily rows, and MANAGEMENT/AUDITOR only.
- **Wheel pickers (not critical, Amin 2026-12-29; not scheduled):** hour and minute wheels on mobile, also usable with the mouse wheel on desktop; typing stays. Amin's candidates: `@ncdai/react-wheel-picker` (he likes it), `react-mobile-picker`, `embla-carousel-react`; Claude may choose another. Checked 2026-12-29 (`npm` only, not tried): `@ncdai/react-wheel-picker` 1.2.4, peer React 16.8–19, about 35 KB unpacked, listens to `wheel` events. Estimate 200–300 lines (Claude), above Amin's 200-line limit for adding it to a phase. Claude's view: Phase 11.
- **Jalali date with wheels (idea, same status):** three wheels (year, month, day; month length from `jalali.ts`) as an easier step before the full date popup. Feasible in Claude's view; decide with the time wheel.
- **Request file in the company format (design recorded 2026-12-29; build when Amin asks; Post-MVP or post-pilot; format to come from Amin):** an `EXPERT` or `MANAGEMENT` generating it gets an editable panel of the lines of the linked requests (change quantity, add or delete rows). A repeated LISTED part is summed, the row coloured with a small warning mark that on click says who asked how much. Every row shows the requester's name. (The file design differs from the copy text: it is editable and warns on summed rows.)
- **Content chips** (estimate 60–100 lines; separate sub-phase, Claude suggests before the pilot): keep «عمومی», split «عمومی (بدون تجهیز)» into «بدون تجهیز», «تجهیز دارد», «وصل به توقف». The detail page says «بدون تجهیز» for a general-type report that HAS an equipment (wrong). «وصل به توقف» needs a backend flag and is visible to everyone who sees the report.
- **Warning mark on a `MONITORING` that overlaps a stop** (Amin wants such a report flagged: a later stop or correction can create the overlap, and confirmed date-only reports overlap too). Computed on read, for `EXPERT`/`MANAGEMENT`/`AUDITOR`, no column. Not built; Claude suggests with `7d` (timing not confirmed by Amin).
- **Interactive guide «راهنمای تعاملی»** (Post-MVP): asks step by step and picks or sets the choice; skips the stopped question the system knows; offers part request or work.
- CSV import of the lists by CLI and reopening a closed episode: before the pilot.
- **With `7d`, before the pilot:** forbid changing the equipment of a report that has a request link (source or request); work reports on a closed episode (no restore, wholly inside); a report partly outside is never moved automatically (correct it, file Monitoring, or MANAGEMENT widens first); episode correction SCREEN; how to fix reports that a correction would exclude; stopped/restored not editable after submit (proposal); re-estimate and probably split `7d`.
- **`7e`:** soft delete and restore; a report with a linked request cannot be deleted, not even soft delete (Amin, 2026-12-28; Claude assumes an already deleted request no longer blocks, not confirmed); forbid deleting an opening/closing report until the episode is corrected (proposal).

### Security and operations roadmap (Amin, 2026-12-30; separate prioritised tasks, not built here)
- Access: server-side permissions everywhere and no access by manipulated ids; keep Argon2id; login rate limiting (check the existing lockout against it) and consider MFA for privileged accounts; revocable sessions.
- Application: review SQL injection, XSS, CSRF; `Secure`/`HttpOnly`/`SameSite` cookies; constrained inputs; no secrets or sensitive data in logs or errors; restrictive CORS and security headers.
- Infrastructure: HTTPS in production; PostgreSQL not reachable directly from the public internet; restricted admin/SSH; managed secrets; updated OS, dependencies and containers.
- Audit: protected logs of sign-ins, record changes, permission changes and other sensitive actions; ordinary users cannot alter history.
- Backup and recovery: automated, encrypted, independent off-site copies with restricted access, retention rules, periodic restore tests (a backup is unverified until restored); evaluate PITR/WAL; **define RPO and RTO before production.**
- Before real data: independent Security and Operational Readiness Review (authorization and API; app, database and hosting configuration; audit and integrity; backup and recovery; remaining risks), with OWASP ASVS as reference.

### Priority system (`7f`–`7h`, Post-MVP, design closed)
Levels عادی/مهم/حساس/بحرانی (types may disable); raise ceiling USER مهم, EXPERT and MANAGEMENT بحرانی (note for حساس+); handling: EXPERT ≤ مهم, MANAGEMENT all, plus an EXPERT grant «رسیدگی به بحرانی»; explicit «بررسی شد» by sufficient authority; pinned critical strip, never overdue; lowering from بحرانی is one action (comment after confirmation); unreviewed مهم delayed after 4 days, حساس after 7 (computed); append-only events, peak level; `FOR UPDATE` and expected state; not blocked by lock. Reconcile with the follow-up flag.

### Deferred
Help from another group on a group's work (Amin: happens often; to be solved LATER). Today: the helper can only be added as a participant by the owning group (`EXPERT` always; `USER` if `REPORT_USER_PARTICIPANTS_ALL_USERS=1`), cannot file or open the report. Claude's view: that is enough for the pilot; the alternative is an invitation grant (over 600 lines, security review).

Delegate entry: future Major update; only keep «requesting user» and `created_by` separate. Stated rule: a creator always sees his own reports after leaving a group.

## 4. Plan
- Milestones: `MVP-1` = end of Phase 8, preview with synthetic data for management (target about mid-January 2027, Claude's estimate). `MVP-2` = pilot after Phase 12, real data, 7–10 days, about 45 people, 7 groups, tag `mvp-accepted`; pilot only from `main`.
- Order: `phase-reports-redesign` merged back into `phase7` (done) → `phase8` (branched from `phase7`) → MVP-1 → `7d` → `7e` → `phase7` into `main` (tag `phase7-accepted`) → `phase8` into `main` → 9 → 10 → 11 (pilot blockers only) → 12 → short 13 → MVP-2. Merge `phase7` into `phase8` before the final merges. After MVP: named releases; security hotfixes from `main`.
- Phase 8: design approved, see Section 3 «Phase 8». There is no management KPI list; the catalogue is Amin's and Claude's. The volume is larger than first thought, so `MVP-1` in mid-January is tight (Claude's view).
- Before the pilot, after `MVP-1`: the operating-schedule fix (Section 3).
- Phase 9: CSV/Excel with the same scope. Phase 10: focused independent review before any real data. Phase 12: deployment, smoke tests.
- Cut order if short of time (first cut first): advanced colour coding, USER labor panel, consumable parts, charts. No security item is ever cut.

**Next action (NEW chat):** build `kpi-failures` (backend) from the head of `phase8` (verify Git first). Pushing needs a fresh token. In its PR, first sync `docs/ems-handoff.md` (public copy: the repo copy still shows the state before `kpi-cause-edit` was accepted).

## 5. Open questions and security register

Open (not decided by Amin):
1. EXPERT can delete a failure type of own group that no chip references, including one whose last chip a MANAGEMENT correction replaced (the audit keeps its name). CodeRabbit (PR #51) raised it; left as is (Claude recommends; alternative: EXPERT only deactivates).

Decided (2026-12-28): the operating day is 08:00–24:00; a colleague `USER` sees only the day of a request.

Decided (2026-12-25): episode start/end stay visible to a USER, even where they equal a colleague's work times; he is not shown explicit work hours.

Rule: no known security item moves to Post-MVP without Amin's recorded permission; it may only move to a phase before that.

The open items of the register are kept in the private project copy, not in this public one.

## 6. Reminders
- Amin: deactivate old report types before deployment; fill the real lists (parts and units too); the request-file format; preview data is synthetic only.
- Amin: the Phase 8 design is also in the repository (`docs/phase8-design.md`); ask management whether they want the attendance share.
- On a serious deployment: set default-admin variables, sign in at once, change the password, remove the variables; emergency reset uses a new id each time.
- Old merged `reports-redesign-*` branches are still on GitHub (tags keep the history).
- At fine-tune time: the 6c «افزودن همه» button (absent on purpose).

## 7. Fine-tune list (none blocking; prioritised with Post-MVP after the pilot)
- A stalled response body is given up at the deadline but the read itself is not cancelled (PR #65 review).
- Drafts, one pass: an old page or rollback drops newer draft keys (part lines included, so an old page can file a `TOPIC` without its lines and without follow-up; CodeRabbit PR #57, deferred on the deploy-together rule); submitting from a second device consumes a newer saved draft it never loaded; second tab with an older revision consumes the newer draft; discard during the first save may leave it; form not locked while a stop loads; no autosave-resume test after a failed discard.
- Downgrade of `e4a7c2b9d610` (CodeRabbit PR #57, Claude recommends leaving it): may delete an unused unit of the same name that existed before, or a seeded unit referenced only by a draft.
- Coloured info cards on the equipment page (title or icon too; 100–200 lines, estimate; may be post-pilot).
- Guarded downgrades of older migrations check for emptiness without locking the table (fixed only in `b4d8e2f6a931`); downgrade only with the application stopped.
- Overlapping retry of one submission: if a referenced part is merged away between the two, the second gets `part_not_found` instead of the stored report (a further retry returns it; nothing duplicated).
- Intermittent tests (`usersEdit.test.tsx` «offers each action only where it applies», `reports.test` «shows only the default columns»).
- Phase 11: column/picker widths, one-line labor rows, RTL selected alignment, rounded default time, persistent «افزودن خودم», date shortcuts, «اعمال یک مقدار به همه», dev tooling, phone message placement, PWA, bundle splitting.
- Auth UX: `PasswordField` in users panel; separate «account deactivated» message; EXPERT under the strict rule; temporary-password expiry; change-page minimum length; CLI note for default admin.
- Reports: per-user columns, filters in URL, `invalid_description` text, co-participant suggestions, previous equipment's rows while history loads, older closed stops beyond 5.
- Personnel import: per-row edit/delete, bulk decision, similar group codes, full valid-row list, history switches. Users panel: single edit dialog, same-name warning on edit, sorting, tag colours.
- Re-test on real devices: menu, dialogs, copy on plain HTTP, AUDITOR in a browser, a real personnel file.

- After submitting a report the confirmation page offers only «new report»; add a way back to where the author came from (e.g. the stop page or the equipment page) (Amin, 2026-12-29).
- From `redesign-request-ui`: the stop-button prefill still uses the draft-keeping test, so one or two rows typed while the equipment loads can be replaced (same weakness fixed for the source prefill); a restored draft whose base was already ineligible shows no «attached again» banner; the hidden-lines warning names a listed part only as «قطعهٔ فهرست»; no test for a group change with a listed part in a pending request (relies on the row warning and the server refusal).

- A typed end time hidden by switching to `TOPIC` gives no notice (CodeRabbit PR #64; the value stays in the form).

## 8. Future / Post-MVP
- `PM` report type (idea): like monitoring but several equipment at once; labor time split equally between them (Amin: matches experience). Needs its own design.
- Browser warning on leaving or closing a page with an unfiled request or unsaved work (post-pilot, Amin 2026-12-28).
- **Measure units (idea, Post-pilot; not light: schema, form and statistics):** categories length (m, cm, inch), area (m², cm²), volume (litre, m³, ft³), count (عدد، جفت، دستگاه، شاخه، ورق/برگ، حلقه), weight, packaging (بشکه، بسته، رول، پک، ست، کیسه) with a description (e.g. pack of 5; cement sack 50 kg). MANAGEMENT picks the category per part, the user picks a unit of it, with a default. Until precision is asked for, consumption is reported in packs. Later a pack unit inside a measure category (e.g. کلاف under length) asks the amount per pack on the line: 2 × 100 m = 200 m. Goal: fewer «سایر» and no mixed units.
- Priority system, manual lock, audit-log viewer and edit history, custom report builder (MANAGEMENT), equipment analysis report, daily consolidated group report, group-specific restore lists, printable supply request, dark mode, photos, PWA and Phase 9b (idle timeout, enrolled devices, PIN), periodic service as built-in kind, operating hours per equipment.
- Overlapping stop episodes (EXPERT/MANAGEMENT; downtime counted once) and an «open defect» entity for failures that do not stop equipment: Amin would like both for the pilot if possible. Merging two episodes; merging list items.
- Bulk equipment description update; single-equipment hard delete; person merge / unreferenced delete; person position; mobile-view grants; updating persons from Excel; Jalali date popup; personal teams; delegation; messaging project; several deployments feeding a management dashboard (idea only).
