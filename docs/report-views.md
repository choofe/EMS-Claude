# Reports — read side (Phase 7a)

All routes need `report.view` (USER/EXPERT: their groups; MANAGEMENT/AUDITOR: everything). Scope is always
`reports.group_id` (the frozen snapshot), never the equipment's current group. Soft-deleted reports are hidden from
everybody until sub-phase 7d. A report outside the caller's scope is absent from lists and `404 report_not_found` on
detail (same answer as a missing id).

| Route | Purpose |
|---|---|
| `GET /reports` | list, newest event first, `cursor` pagination (`limit` 1–100, default 25) |
| `GET /reports/columns` | column registry for the caller (`key`, `label_fa`, `default_visible`, `sortable`) |
| `GET /reports/{id}` | detail: full description, lock state, participants allowed for the caller |

**List filters:** `date_from`, `date_to` (event time; must carry a UTC offset, naive values are `422`), `report_type_id`, `group_id`, `equipment_id` (this is the
equipment history), `equipment_code` (partial, case-insensitive), `created_by`, `general_only`, `report_number`
(partial), `q` (description text; `%`/`_` are literal), `mine` (reports the caller participates in). Filters only
narrow the caller's scope. `sort_by` ∈ `event_datetime` | `created_at`, `order` = `asc`|`desc`; the cursor is opaque
(`422 invalid_cursor` if tampered). Ties are broken by report id, so pages never repeat or skip rows.

**General reports** have `equipment: null` and `is_general: true`.

**Labor rows** (`my_minutes`, `total_minutes`, `people_count`, detail `participants`):
- anyone sees his OWN row in any report he can see (`my_minutes`, `participants[].is_me`);
- ALL rows of a report only where `labor.view` allows: USER → reports he created, EXPERT → reports of his groups,
  MANAGEMENT/AUDITOR → all. Otherwise `total_minutes`/`people_count` are `null` and `participants_complete` is `false`;
- being a participant never grants access to a report of a group the caller does not belong to.

**Moved equipment:** with an `equipment_id` filter, `other_group_reports_may_exist` is `true` when the equipment has
reports of a group the caller cannot see (never a number). Always `false` for MANAGEMENT/AUDITOR.

**Column registry** (`app/services/report_columns.py`): the code-level list a future per-user column choice will use.
Choosing columns is cosmetic only: the API never returns data the caller may not see.

The UI (list, detail, equipment history) is Phase 7b: see `docs/frontend.md`.

Not in 7a/7b: edit marker / history (7c), lock and soft-delete actions (7d), priority fields (7e–7g). The
USER labor panel (own minutes in non-member groups, 60-day window) belongs to Phase 8.

## Redesign `Ra` additions

List items and the detail also carry `ended_at` (end of the report's work session, nullable), `time_unknown` (date-only report: `event_datetime` is a placeholder, show the date only) and `report_type.kind` (built-in kind code, `null` for manager-created types). See `report-creation.md`.

## Restricted rows (`redesign-visibility`)

Decided by Amin on 2026-12-20; it amends Master Prompt Sections 9, 12 and 19. A viewer who may not see all labor of a
report (`can_see_all_labor` is false: a USER looking at a colleague's report) gets a RESTRICTED row, in the list, the
equipment history, the detail and the failure summary alike (they all use `report_views._item`):

- Present: `id`, `report_number`, `event_datetime`, `time_unknown`, `group`, `report_type`, `equipment`, `is_general`,
  `creator`, `description_summary` (and `description` in the detail), `restricted: true`.
- `null`: `created_at`, `ended_at`, `is_locked`, `locked_at`, `my_minutes`, `total_minutes`, `people_count`. The start
  together with the end, or with the creation time, would let him estimate working hours.
- A colleague's `MATERIAL_REQUEST` (`redesign-request-atomic`): the server dates a request, so its event time is its creation time (and, for one filed with its base report, the base's). A restricted viewer gets the day only: `event_datetime` = 08:00 `Asia/Tehran` of that day with `time_unknown: true`. The list filters, sorts and builds its cursor on that same value, and the episode page orders its rows by it (`app/services/report_time.py`). Report numbers still show the order of creation.
- The detail's `participants` still holds his OWN row (the UI shows it as «my labor time»); nobody else's.
- `my_minutes_total` of an episode summary is computed from his own participant rows, not from the restricted rows.
- Not restricted: the creator of the report, and EXPERT (own groups), MANAGEMENT and AUDITOR (`restricted: false`).
- A viewer without full labor visibility (a USER) may NOT sort by `created_at` (`422 invalid_sort`; `sortable: false` in the column registry): the cursor would carry the hidden time and a crafted cursor could bisect it (CodeRabbit finding on PR #40).

## Follow-up state

Every viewer of a report, restricted rows included, gets `followup` (`null` when not asked; else `done`, `done_at`, `done_by`).
The detail also has `can_mark_followup`. `GET /reports?followup_pending=true` lists open requests only.

## Extras (redesign-report-extras)

- **Copy text** (report page; format of 2026-12-29): a preview built only from what this viewer got, in this order: `تاریخ ساعت` (day, start, duration in decimal hours; no duration without an end), `کد تجهیز`, `شرح فعالیت`, `ساعت و نفرات` (optional, off by default, only visible rows), `قطعات مصرفی`, `وضعیت تجهیز بعد از کار` (failure reports), `قطعات درخواستی`. No report number, type, creator, causes, actions or line notes. «قطعات درخواستی» are the lines of linked requests still waiting for follow-up, with several requests grouped under each requester's name (named once), one requester's listed parts added up per part and unit, «سایر» lines as written; a request's own report lists its own lines. No warning is shown (Supervisor, 2026-12-25).
- The detail answer has `failure` (`role`, `causes`, `actions`) for a report attached to a stop. Chips are scoped by the episode's frozen group (empty for a viewer outside it); actions only for `RESTORE`/`INSTANT`.
- **Help** beside «وضعیت تجهیز بعد از این کار»: a text table of the four situations (to be replaced by the Supervisor's infographic).
- **Colours**: the report type is a chip in a theme colour per built-in kind; generic types are neutral.

## Requests of a stop (redesign-time-input, Supervisor 2026-12-29)

- `GET /failure-summary/episodes/{id}/requests`: every material request of the stop that the viewer may see (`id`, `report_number`, `followup_done`, `creator`, `part_lines`; no times, no people). Same `404` as the episode itself.
- Episode page: button «دیدن درخواست‌های قطعه». Listed parts are added up by part and unit with the number of requests («در ۳ درخواست», followed-up ones counted and marked). «سایر» lines are never added up.
- A request on a colleague's report starts from the stop page: its description dialog (restricted viewer), or the report page reached from the stop page. The report page reached any other way hides the button on a colleague's FAILURE report and links to the stop («صفحهٔ توقف»); if the viewer cannot see that stop (equipment moved), the button stays, since there is no other route. A topic and one's own report keep the button. This is a screen rule; the server permission is unchanged.
- Copy text: waiting requests are grouped by requester (named once); one person's listed parts are added up the same way.
- `failure` in the report detail carries `episode_id` (null when the stop belongs to a group the viewer cannot see).
