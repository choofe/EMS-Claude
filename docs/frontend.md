# Frontend (Phase 4b)

React 18 + TypeScript + Vite + MUI (RTL, Vazirmatn font bundled locally — no external CDN, which matters for users in Iran).

## Run
```bash
cd frontend && cp .env.example .env && npm install
npm run dev          # http://localhost:5173  (use "localhost", not 127.0.0.1)
npm test             # vitest (45 tests)       npm run typecheck      npm run build
```
Backend must be running (`uvicorn app.main:app --reload` in `backend/`) with an admin created via
`python -m app.cli create-user ...`. Log in with that user.

## Structure (logic is deliberately separate from look, so the UI library can be swapped later at low cost)
| Folder | Contents |
|---|---|
| `src/api/` | `http.ts` (client, token handling), `resources.ts` (one function per endpoint), `types.ts` |
| `src/auth/` | `AuthProvider` (session state), `guards` (route protection — convenience only, the API enforces everything) |
| `src/i18n/messages.ts` | Persian text for every stable backend error code |
| `src/lib/` | `dates.ts` (Jalali / Asia/Tehran display), `access.ts`, `useLoad.ts` |
| `src/components/`, `src/pages/` | MUI presentation |

## Session rules (implements docs/auth.md)
* Access token: **memory only** (a test fails if it ever reaches localStorage/sessionStorage/cookies). A page reload
  restores the session through the HttpOnly refresh cookie.
* Refresh is **single-flight** (one shared promise per tab, Web Locks across tabs); React StrictMode's double mount
  still issues one refresh. `/auth/refresh` and `/auth/logout` send `X-Requested-With: ems-web`.
* 401 -> one refresh -> retry once; a second 401 or a failed refresh signs the user out with a notice.
* `403 password_change_required` -> `/change-password`.

## Dates
The server stores UTC. The UI shows the Persian calendar in `Asia/Tehran` via the browser's `Intl` (no dependency;
handles the historical +04:30 DST). A timestamp without a timezone designator is treated as UTC. Tests run in a
non-UTC timezone and share boundary fixtures with the backend (`tests/test_jalali.py`). `jalaali-js` is only needed when
users TYPE dates (Phase 6) — **not used**: typed Jalali dates are converted by `lib/jalali.ts`, which searches with the same `Intl` formatter that renders dates (so display and input can never disagree) and rejects non-existent days.

## Pages
Login · forced/voluntary change-password · Reports list and detail (all roles, Phase 7b) · Dashboard (at `/dashboard`: MANAGEMENT, AUDITOR, EXPERT; below) · Users (MANAGEMENT writes, AUDITOR reads) ·
Groups · Equipment · Report types (everyone reads their scope; MANAGEMENT writes) · Settings (MANAGEMENT only).

## Equipment import page (Phase 5)
`/equipment/import`, MANAGEMENT only: group + file → preview → confirm; history with undo. Uploads use `request(..., { form })`
(no Content-Type header, the browser adds the boundary); the template is fetched with `{ blob: true }` through the authenticated client.

## Report entry page (Phase 6)
`/reports/new` (USER, EXPERT, MANAGEMENT; AUDITOR has no menu entry and is redirected). Backend rules: `docs/report-creation.md`.
- **Type first.** The page opens with the type chooser only: one card per type with an auto-generated rules summary («ساعت کار: الزامی · تجهیز: اختیاری») and a «؟» guide (management-written `help_fa`); the last used type is highlighted. After choosing, the rest of the form follows that type; «تغییر نوع» brings the chooser back.
- **Three modes for labor AND equipment** (`REQUIRED` / `OPTIONAL` = hidden behind a button / `NONE`). Changing the type keeps what was typed in memory, but the NEW type decides what is shown and what is sent; if data becomes hidden a visible notice says so, hidden data is never sent, and the button/back-to-previous-type brings it back. REQUIRED labor is pre-filled with the author and `DEFAULT_LABOR_MINUTES`; removing the author's own row first asks for confirmation, then warns with «افزودن خودم»; submitting with nobody listed is blocked («ساعت کاری وارد نشده است»).
- Order: type → equipment (search + «میان‌بر» chips; or the optional button) → group (only for a report without equipment; preselected when you have one) → Jalali date + time → description → labor (hours and minutes boxes, whole numbers, max 24 h, presets, live total). People come from `/reports/participant-candidates` (same eligibility function as the server check); changing the report's group removes people not eligible there, with a notice.
- **Favorite people (Phase 6d):** in every person picker a star beside the search box toggles «فقط ستاره‌دارها» (stored on the server per user; shared by all rows of the form), and every listed person has a star at the far end of the row (the author's own entry has none). Starring never selects the person; a row that already holds a person can still be searched (the picker gives MUI ONE stable `value` object, otherwise MUI resets the text box to the name on every keystroke); un-starring in starred-only mode removes the person at once and shows a message at the top with «بازگردانی» and a close button (several messages stack, newest on top, each with its own timer and undo); the messages are rendered in `<body>` (Portal) and shifted by `window.visualViewport.offsetTop`, so on phones (keyboard open, zoom) they stay inside the visible area, not at the top of the page (state and messages: `pages/report/favorites.tsx`; the list always re-reads the server after a change). Details and rules: `docs/report-creation.md`.
- **Dates**: two text boxes (Jalali date, 24 h time; Persian or Latin digits). Time may be typed short (`parseTimeText`): `10` = 10:00, `10.5` or `10/5` = 10:30, `10.15` or `10/30` = minutes; one digit after a separator is only `5`; the box is rewritten as `HH:MM` when left; time boxes open the decimal keypad. conversion in `lib/jalali.ts` uses the same `Intl` formatter that renders dates, so display and input cannot disagree; non-existent days are rejected.
- **Two layers protect what the author types** (2026-10-24):
  1. **Device-local working copy** (`lib/localDraft.ts`, `localStorage`, keyed by user id, time-stamped, remembers the server draft id/version it was based on). Written ~0.3 s after every edit and when the page is hidden; costs the server nothing; survives offline editing, a killed tab, a reload (the Vite dev server reloads the page when its connection returns — production does not, but phones kill tabs). Removed on submit, on «دورانداختن پیش‌نویس» and on explicit sign-out; KEPT when the session merely expires; every OTHER user's copy is deleted the moment a different user signs in.
  2. **Server draft** (cross-device, ONE per user) — only for report TEXT, i.e. large work: choosing a type/equipment/people never creates one. Schedule (`lib/saveSchedule.ts`): first save after ~100 changed characters or ~25 s since typing started, the next after 70 / 20 s, then 45 / 15 s, with a floor of 20 characters / 10 s (whichever comes first); plus an immediate save when the page is hidden (app switch, screen lock) and the button «ذخیرهٔ پیش‌نویس».
- **Opening the page decides between the two copies**: nothing → empty form; server draft only (another device) → restored automatically (nothing to lose); local only → restored with a banner; both and the local copy is built on the current server version → the local one (it is newer, e.g. edits made offline); both and the server moved on (or the local copy never reached the server) → **the author chooses** (times shown) and the other version is kept for «بازگرداندن» (undo) until the next server draft version or the submit. A local copy built on a draft that no longer exists (submitted/deleted elsewhere) is restored but cannot be re-submitted by accident (see below).
- **Sign-out** (explicit) deletes the author's server draft(s) and the local copies; when this device holds unsaved report work it asks first («خروج و حذف پیش‌نویس»). It is best-effort with ONE ~4 s deadline for the whole clean-up (listing and deleting; in-flight requests are cancelled when it passes): offline or stalled, signing out still works.
- **One submission = one report.** Every attempt of a submission carries the same `client_request_id` (a retry after a lost response returns the same report: `already_created`); a second tab/device holding the same draft gets `draft_not_found`, which BLOCKS the plain button — only «ثبت به‌عنوان گزارش جدید» (new key) or «شروع فرم جدید» continue. Re-entry is guarded (Enter twice / double tap = one request).
- A `409` conflict (changed or created elsewhere) halts autosave and offers «بارگذاری نسخهٔ ذخیره‌شده»; a `404` on save never recreates the draft. Submit halts autosave, waits at most 8 s for an in-flight save, and creates a draft first when none exists.
- **No request hangs the UI**: every API call times out after 30 s (uploads/downloads 120 s) and fails with «ارتباط با سرور برقرار نشد»; a heartbeat (`POST /reports/heartbeat`, 60 s) warns when the server is unreachable.
- Reloading never renders the previous load's data (loads are stamped with an epoch): a discarded draft cannot reappear.
- **Report types page** (management/auditor only: no menu entry, route guarded; users meet the types through the picker and its guide) edits `labor_mode`, `equipment_mode` and the guide text.
- **Landing page** (`lib/access.ts: landingPath`): every signed-in role starts at `/reports` (Phase 7b, below); the dashboard is at `/dashboard`.
- Not done (later): offline-lite on phones, idle-timeout UI countdown, UX batch (shorter menus, «اکنون» rounding, day buttons, apply-to-all), quick-add people, teams.

## Personnel import page (phase-personnel, Pe)
Route `/personnel/import` (MANAGEMENT only; menu entry «ورود گروهی افراد»). Code: `src/pages/personnel/` (`PersonnelImportPage.tsx`, pure logic in `personnelImportState.ts`, Persian texts in `personnelImportMessages.ts`), API in `personnelImportApi` (`api/resources.ts`).
- Flow: choose `.xlsx`/`.csv` -> ONE `POST /personnel/import/preview` (no corrections) -> the answer and the file stay in page state (a refresh starts over) -> `POST /personnel/import/commit` with the file, `preview_sha256` and the corrections list.
- Two lists: «قابل ورود» (counts, the 10-row `sample` the server returns, and the FULL list of rows that need a group decision) and «نامعتبر» (rows with row errors, including duplicate personnel code or mobile; they are not imported and not fixable here). Both lists show 50 at a time with «نمایش بیشتر» and «X از Y». The full list of valid rows is NOT available before commit (the backend returns only the sample; Amin's decision, 2026-11-18: no backend change, feedback after use); the people of a batch are listed after commit by the history page (`Ph`).
- Fixing invalid group codes: only by choosing one of the ACTIVE groups (`GET /groups`, no free typing), by removing the code (`x`, the person stays) or by dropping the row. The preview is not repeated after a fix: the counts are computed in the page (`summarize`) and the server re-validates every correction at commit. «ورود» stays disabled while a row with an undecided code remains or nothing is importable.
- After `import_conflict`, `correction_group_invalid`, `file_changed`, `nothing_to_import` or a stale-corrections answer (`correction_row_not_found`, `correction_token_not_found`, `duplicate_correction`) nothing was imported: the page shows the personnel text of the code and starts over. `group_issues_unresolved` (a group changed after the preview) also starts over, and the group list is reloaded; `invalid_corrections` keeps the state. The personnel texts of the shared codes are page-level overrides (`personnelErrorMessage`), so the equipment import keeps its own texts.
- `CSV` problem report BEFORE commit: `POST /personnel/import/problems.csv` with the file and the CURRENT corrections, saved as a blob (the request carries the manager's token; there is no public link). AFTER commit the report is built in the page from the commit answer's `errors` (`importedProblemsCsv`; the file is never re-analysed once the people exist, the database would report them as taken). The `CSV` columns are `row, first_name, last_name, personnel_code, problem_code, description_fa` (names absent from an error stay empty).
- Limits: replacement options come from ALL pages of `GET /groups` (active ones only); the commit is blocked above 2,000 corrections (the server's limit) and `invalid_corrections` keeps the file and the decisions; token keys are prefixed so a code like `constructor` is an ordinary token.
- The link to the import history page is added with `Ph`.
- **Sub-phase `Pj` (frontend of `Pi`; no backend change):** both lists show «نام‌خانوادگی (کد پرسنلی)» (`personLabel`; the code alone when the last name is absent: the backend omits the key, it never sends `null`). The template button is «قالب Excel», a plain download link to `${BASE_URL}personnel-import-template.xlsx` (`frontend/public/`); the old `CSV` template button and its function are gone. The help text names the Persian headers and says a mobile with or without the leading zero is accepted.
- **Same-name notice** (non-blocking): ONE warning above the lists (`SameNameNotice`) plus a «هم‌نام‌های موجود» dialog (`SameNameDialog`): per file row its matches (code or «بدون کد», active, «دارای پروفایل», groups, «و N مورد دیگر» from `matches_total`), with BOTH mobile numbers (only when the backend sends them: `personnel.mobile.view`) and the differing digits in red. Rows dropped through a group decision leave the count and the dialog (`sameNamesAfterFixes`); a list shorter than `same_name_count` is flagged as incomplete.
- **Conflict clusters** (`file_conflicts`): an error-coloured banner («تعیین‌تکلیف») plus a dialog (`ConflictDialog`) with every row of each cluster (names, code, mobile, groups; differing digits in red). «نگه‌داشتن این ردیف» keeps that row and drops the others, «همه کنار گذاشته شوند» drops all; after each choice the preview is re-run with the rows chosen so far (`dupRows`), the group decisions are kept, a failed re-run keeps the page as it was. «ورود» is disabled while a cluster is open (`canCommit`), and the server also refuses (`file_conflicts_unresolved`, which restarts the page). A same name with different code AND mobile (`same_name_in_file`) is an info banner plus a read-only dialog. A drop decided in a group row stays a drop even when a repeated preview no longer lists the row as a group issue (`droppedByFix`). A file has at most 200 rows.

**Empty drafts (`reports-redesign-blank-draft`).** A form with no description and fewer than three people is not kept on the device, and such a server draft is deleted when the page opens, whatever else was chosen in it (equipment, stop status, times, chips).


### Personnel import history page (phase-personnel, Ph)
Route `/personnel/import/history` (MANAGEMENT only). Entry points: the menu group «ورود گروهی» (below) and the «تاریخچهٔ ورود گروهی» button on the import page (at the opposite end of the header from «قالب Excel»). AUDITOR gets no page (Amin 2026-11-23), although the read endpoints stay open to AUDITOR. Code: `PersonnelImportHistoryPage.tsx`, pure helpers in `personnelHistory.ts`, texts for `batch_changed`, `nothing_to_cancel`, `import_batch_not_found` in `personnelImportMessages.ts`, API `personnelImportApi.batches/batchPeople/cancelPreview/cancel`. No backend change.
- List: one clickable card per batch (no buttons on the card), 25 at a time with «نمایش بیشتر» (appends the next 25; a stale answer never replaces a newer one); «X از Y ردیف وارد شد» (`created_count` of `created_count + rejected_count`, which equals every row of the file because a commit is refused while a group issue or a conflict is left); every batch has an explicit status chip: «بدون لغو», «بخشی لغو شده», «کامل لغو شده».
- Details dialog (opens on a click of the card): summary, the people as they are NOW (names, code, groups, inactive / has-profile chips; 25 per page from the server), and the cancel section at the bottom. Mobile numbers are shown at once on a desktop screen and on a phone only after «نمایش شماره‌ها» (a convenience, not a security measure: the server decides who receives the number, capability `personnel.mobile.view`).
- Cancel (two steps inside the dialog; shown only while `remaining_count > 0`, so a partly cancelled batch can be cancelled again): «لغو این ورود…» loads the preview (writes nothing: how many go, how many stay and why: profile, reports, labor rows, stars); the confirm needs the tick «متوجه‌ام که حذف این افراد برگشت‌پذیر نیست» and sends the preview's `fingerprint`. On `batch_changed` or `nothing_to_cancel` nothing was deleted: the message is shown, the numbers are reloaded, the tick is cleared and the manager confirms again (never repeated automatically). After success a notice «N نفر حذف شد و M نفر ماند.» is shown and the list is reloaded (everything already shown, at most 100).
- The `CSV` problem report is NOT part of the history: the file is not stored, so a past batch cannot produce it (the report is available on the import page before and right after the commit).
- Menu (`AppShell.tsx`): MANAGEMENT sees ONE group «ورود گروهی» (collapsible) with three pages: «ورود گروهی تجهیزات», «ورود گروهی افراد», «تاریخچهٔ ورود گروهی افراد»; the equipment import history will join it later. The group opens by itself when the route is one of these pages (also when the manager had closed it and moves in through a page link); only the current page is highlighted. Other roles see none of it.
- Fine-tune candidates (Amin, 2026-11-23, NOT built): a switch «نمایش لغوشده‌ها» (default off; needs a `status` filter in the batches endpoint); per-person cancel (one person of a batch); a per-person removable / not-removable status with the reasons in the people list (needs the reasons per person from the backend).
## Reports list, detail and equipment history (Phase 7b)
`/` sends EVERY signed-in role to `/reports` (`lib/access.ts: landingPath`, decided by Amin 2026-11-07); what the list shows is
decided by the backend scope (docs/report-views.md). The dashboard moved to `/dashboard`.
- **List** (`pages/reports/ReportsListPage.tsx`): table on desktop, cards on phones (same `md` breakpoint as the shell). Table columns
  come from `GET /reports/columns` (only `default_visible` ones that have a cell renderer; a future per-user choice only changes that
  list); `event_datetime`/`created_at` headers sort. Filters and sort sit behind one «فیلتر و مرتب‌سازی» button (closed by default on a phone, open on desktop; a badge counts active filters, «پاک کردن فیلترها» resets them; the sort selector is the only sort control on phones). Filters: report number, equipment code, description text, type, group, Jalali
  from/to date (typed text; an invalid date is shown and never sent; `to` = last minute of that day), «مشارکت من», «فقط عمومی». Text
  filters are debounced; any filter change restarts from the first page; «بیشتر» appends the next cursor page, and an answer that
  arrives after the filters changed is dropped. General reports carry an «عمومی (بدون تجهیز)» chip.
- The shell's menu button toggles the drawer (a second tap closes it; fixed in 7b).
- **Equipment history** is the last section of the equipment page (below); the list is the same component, fixed to one equipment.
- **Detail** (`ReportDetailPage.tsx`): full description, lock state, and labor behind a collapsed button («دیدن ساعات کاری ثبت‌شده» / «پنهان کردن»). With rows the button appears (wording «دیدن ساعت کاری من» and an own-row-only note when `participants_complete` is false); a complete empty list shows «برای این گزارش ساعت کاری ثبت نشده است»; when the viewer may see no row at all the whole labor section is omitted (no button, and never a «no labor recorded» claim). Missing, foreign and
  soft-deleted reports give one neutral message (`404 report_not_found`).
- Not yet: the «edited» marker (7c), lock/delete actions (7d), priority (7e–7g), per-user column choice, Jalali date picker (6e).

## Forgotten password (current process)
There is no email/SMS service in the MVP, so there is no self-service reset. The user tells a manager; the manager opens
**Users -> actions -> "تعیین رمز موقت"**, enters a temporary password (the user must change it at next login, all their sessions
are ended). The login page says so. A later "request a reset" page would only record a request for managers to act on
(username-only form, identical response for existing/unknown names, rate-limited) — needs a new table and its own decision.

## Not yet covered
Real-browser run (only jsdom tests so far); bundle splitting (single ~600 kB chunk); report edit/lock/priority screens (Phase 7c+); Audit-log viewer.

## Users list (sub-phase Pf)

Page `/users` (`pages/UsersPage.tsx`), read-only part of the personnel users panel; creating and editing people comes in `Pk` and `Pl`.

- Columns: name (with the username under it), «کد پرسنلی», mobile (MANAGEMENT only: AUDITOR gets no column because the server sends no number; on a phone the column is added with «نمایش شماره‌ها»), role label (or «—»), group tags, state tags in faded colours (blue «دارای حساب», yellow «بدون حساب»; «فعال/غیرفعال», «ورود خاموش» for a profile whose login is off, «تغییر رمز در انتظار»). The «؟» in the state header explains the tags.
- Group cell: tags of the group codes; MANAGEMENT and AUDITOR show «مدیر» / «بازرس ارشد» and are never marked; a person with `needs_group` shows a faded-orange «بدون گروه» tag and the row gets a very light orange tint. The server already orders such people first on every page (`needs_group` is one server definition shared with the banner).
- Filters: role, active, «حساب» (`has_login`); the search also matches a personnel code exactly.
- `NoGroupBanner` (MANAGEMENT only; on the users page and on the landing page `/reports`): the text and count come from `GET /users/no-group-alert`; «×» hides it for the sign-in session (`sessionStorage`, per user id; cleared at every sign-in and sign-out); the alert is read again whenever the users list changes, because the server lowers its stored count only when it sees the lower count; «دیگر نشان نده» calls the dismiss endpoint (the server then shows it again only when the count grows) and hides it for the session; a failed dismiss keeps the banner and the button says «ثبت نشد».
- `components/HelpHint.tsx`: a «؟» whose click or tap opens a small dialog with the text in the normal font size; it closes with «بستن», «×», Esc or a click outside; no hover tooltip and no timer.
- Words: the dashboard figure and the groups-page column say «پرسنل»; the role `USER` is displayed «تکنسین کاربر» (the label comes from the database, migration `c5a1f7d3e902`).
- The legacy create form (`POST /users`) is untouched until `Pk`.

## Creating people and accounts (sub-phase Pk)

Page `/users`, MANAGEMENT only (the buttons and menu items are not rendered for AUDITOR).

- **«فرد جدید»** (`pages/users/NewPersonDialog.tsx`): first name, last name, personnel code, mobile, groups; the switch «ساخت حساب ورود» adds username, account type (only `USER` and `EXPERT`, labels from the roles API; MANAGEMENT and AUDITOR are reached later by a role change) and the password chooser. ONE request `POST /users/people` with the optional `profile`. The save button stays disabled until the four identity fields are filled and, with the switch on, the username and a password exist. The form starts clean every time.
- **«ساخت حساب ورود»** (row menu, only for an ACTIVE person without an account; `pages/users/CreateProfileDialog.tsx`): username, type (default `USER`), password chooser; `POST /users/{id}/profile`. The chooser reads the person's stored mobile and code.
- **Password chooser** (`components/PasswordChooser.tsx`, logic in `lib/passwordMethods.ts`) is shared by both forms and by the existing «تعیین رمز موقت» dialog. NO method is preselected and saving stays disabled until one is chosen. Methods: random (8–10 characters of lowercase letters and digits without `0 o 1 l i`, shown with copy and «رمز دیگر»; it is gone once the dialog closes), the mobile number, derived (the mobile with its last four digits replaced by the personnel code padded to four digits) and manual typing. «موبایل» and «مشتق» are disabled without a valid mobile / code or when the result would be a certain refusal (the client mirrors the server's «too simple» rule; the common-password list stays server-side). Everything is computed in the browser; the method is not sent or audited. For a MANAGEMENT or AUDITOR target (only the reset dialog can reach one in this sub-phase) a mobile or derived password locks «تغییر رمز در اولین ورود» on with a warning; EXPERT is not included (fine-tune list).
- Minimum length: the users page reads `PASSWORD_MIN_LENGTH` from `GET /settings` (default 8 when it cannot be read); the random password is never shorter than it and the 11-digit methods are disabled below it.
- Errors: `personnel_code_taken`, `mobile_taken`, `invalid_personnel_code`, `invalid_mobile`, `user_has_profile`, `person_inactive`, `invalid_profile_role` have Persian texts in `i18n/messages.ts` next to the existing name, username and password-policy texts.
- The legacy «کاربر جدید» form and its button are REMOVED from the UI (the Supervisor approved the new form); `POST /users` stays for the command-line tool and tests. Until the role-change control of `Pl`, a manager or auditor account is made by creating a `USER`/`EXPERT` account and changing its role in «ویرایش نام و نقش».
- **Same-name notice** (`NewPersonDialog.tsx`): once both names are typed (400 ms pause), `GET /users/same-name` lists people with the same folded name (count, up to 5 with code, groups, active, «دارای حساب» and mobile, so a wrong prefix is visible). It is a non-blocking warning: a failed or late answer shows nothing and the form is never blocked; a notice for older text is never shown. A taken code or mobile is still refused by the server.
- **Copy button:** uses the clipboard API where it exists; on plain HTTP (a phone opening the dev server by IP) the API is missing, so the visible field is selected and the old copy command is used; if both fail the text stays selected and a message says to copy by hand.
- Tests: `lib/passwordMethods.test.ts`, `pages/users/usersCreate.test.tsx`.

## Editing people and accounts (sub-phase Pl)

All of it is in the users page row menu (MANAGEMENT only; AUDITOR sees no menu). Frontend only: every endpoint already existed (`Pb`). Each action is a small dialog under `pages/users/`:

- **«ویرایش نام»** — names only (first + last name, or the full name of an old person). The role is no longer edited here.
- **«تغییر کد پرسنلی»** (`FieldDialog`) — the FIRST code of an old person needs no reason; CHANGING an existing code shows a warning (the code is the import's duplicate key) and needs a reason (`TYPO`, `UNIT_CHANGE`, `REHIRE`, `ORG_WIDE_CHANGE`, `OTHER`; `OTHER` also needs a note). A code cannot be cleared; the save button stays disabled for an empty or unchanged value.
- **«تغییر شماره موبایل»** — no reason; unique; cannot be cleared; the audit never holds the number.
- **«تغییر نام کاربری»** — only for people with an account; the reason (`TYPO`, `NAME_CHANGE`, `OTHER` + note) is always required. Reports and open sessions are untouched.
- **«تغییر نقش»** (`RoleChangeDialog`) — only for another person's account (never for oneself). It states «from X to Y»; a manager or auditor role shows a warning («بهتر است تغییر رمز در اولین ورود فعال شود»), NOT a forced password change. The change applies at once (audited with the old and new role); `last_management` and `cannot_change_own_role` come from the server.
- **«وضعیت و ورود»** (`StatusDialog`, never for oneself) — two separate switches, each acting at once and each with its own «؟»: «وضعیت فرد» (active/inactive) and «ورود به سامانه» (on/off; only for a person with an account; an inactive person shows the text «فرد غیرفعال است، ورود ندارد» instead). The old «غیرفعال‌سازی» menu item and its confirm dialog were replaced by it.

Reasons and their Persian labels: `lib/personnelReasons.ts`; the reason chooser: `ReasonFields`. Persian messages added for `reason_required`, `reason_note_required`, `invalid_reason_note`, `user_has_no_profile`. Tests: `pages/users/usersEdit.test.tsx`.

### Failure fields and the session end (redesign-form)
- **Session end**: two more boxes (Jalali date, time) for every type that has a session (`labor_mode` not `NONE`); an empty end date means the start date. Client checks mirror the server (after the start, not in the future, nobody's minutes above the session length). `MONITORING` has «ساعت نامشخص» (date only; the stored 08:00 is never shown as a time).
- **Failure report** (`FailureSection.tsx`): after the equipment is chosen the page reads `GET /reports/failure-state`; the author picks stopped / restored (changing the choice shows a hint). The four situations decide what is mandatory (`failureRole` in `reportForm.ts`): every failure report requires the end and at least one person, so labor is shown as required; the one exception is the «فقط اعلام توقف» checkbox (offered only while the report opens a stop), which hides both and sends neither (`redesign-notice`).
- **Chips** (`TagPicker.tsx`): up to 3 causes / actions from `/failure-types` and `/restore-actions` of the equipment's group, or short free text; the first is the main one and tapping another chip makes it the main one.
- **Stale state**: the chosen outcome is kept together with `expected_episode_id`; if the server's state differs (restored draft, `409 failure_state_changed`) the choice is cleared and asked again. Entered labor stays visible.
- **Drafts**: the server draft and the local copy carry the end, `time_unknown`, the outcome, the seen episode and the chips; a local copy written by an older version is completed with empty fields.
- **Deploy the frontend and the backend together**: an older API refuses the new draft keys (drafts stop saving), and an older page (tab left open, frontend rollback) that saves a newer draft drops them. Deploying does not reload open tabs: at a cutover or a frontend rollback, every open tab must be refreshed before drafts are written again.
- **Running stop** (`StopContext.tsx`, redesign-form-context): choosing a stopped equipment shows when it stopped, the opening report and the two latest others (only what `/failure-summary/equipment/{id}` returns to this viewer). Other report kinds are offered «تغییر به گزارش خرابی»; typed text is kept.
- **Button on an open episode** (episode page and equipment card, not for AUDITOR): `/reports/new?stopped_equipment=ID`. A blank form becomes a failure report for that equipment; a form that already holds something is never overwritten: the form says so, and the author goes on with it or discards it with the usual «دورانداختن پیش‌نویس» button.
- **Locked equipment**: a form opened from a stop cannot change its equipment while the request stays in the address (it survives a reload); another report starts from the «ثبت گزارش» menu.
- **Short stop hint**: restored on the spot and shorter than `failure_advisory_minutes` → a Monitoring report is suggested (advice only).

## Episode screens (`redesign-failure-screens`)

A report with `overlaps_with` entries gets a warning icon beside its number; the «برای بررسی» text opens on hover, focus or click (`redesign-notice`, icon since `redesign-stop-time`). The server sends none to a USER.

Read-only screens over the failure summary API (`/failure-summary`, see `report-creation.md`); no backend change.

- `/stopped` — «تجهیزات متوقف»: open episodes the viewer may see, oldest first, with the stop «تا اکنون» (display only) and the
  chips (first chip = main cause, shown filled). Menu item for every role.
- Stop screens show two display-only figures, both rounded down to whole hours and written in days and hours («کمتر از یک ساعت» below one; stored values and statistics stay in exact minutes): «مدت خرابی» (calendar time from the recorded stop start to the restore, or to now; a day is 24 hours) and «توقف در ساعت کاری» (operating hours; a day is one operating day, `operating_day_minutes`, 16 hours by default).
- `/episodes/:id` — one episode: times, downtime, causes/actions, and its reports in time order. A row shows the report number,
  its role (شروع توقف / فعالیت / رفع خرابی / رفع در محل), the start and the creator, nothing else. A report with `restricted: true`
  (a USER looking at a colleague's report) opens `ReportDescriptionDialog`: the description only, plus «برای شما N دقیقه کار ثبت شده»
  when he took part (his own row of `participants`); any other report links to `/reports/:id`. «جمع ساعت کار» is shown only when
  the server sends `person_minutes_total`; `reports_complete === false` shows a notice.
- `EquipmentFailureCard`: the top of the equipment page (below).
- The button «افزودن گزارش فعالیت/رفع» on an open episode: see «Failure fields and the session end» (`redesign-form-context`).

## Equipment page (`redesign-equipment-page`)
- Equipment list: a red «متوقف» chip beside the active state, and the «وضعیت کار» filter (every role; server parameter `stopped`).
- Route `/equipment/:id` (from the list, the report detail and the episode detail). The old `/reports?equipment_id=` address redirects here.
- Order: state (active, working/stopped, total reports, closed stops), the running stop apart, the last 5 closed stops, then the reports.
  Both counts come from `GET /failure-summary/equipment/{id}` and include only what the viewer may see.
- An equipment the viewer may no longer read (inactive, or moved to another group) still shows the reports he may see.

## Follow-up

Chip in the list and the detail (text and icon, not colour alone); the mark button in the detail only when the server says
`can_mark_followup`; filter «فقط پیگیری‌نشده»; checkbox in the form for types with `followup_mode` `OPTIONAL`.

## Lists page (`/lists`, `reports-redesign-lists-page`)

Management of the failure-type and restore-action lists, one tab each. MANAGEMENT adds, renames, deactivates, activates and deletes (delete is offered only for an unused item); An EXPERT sees the failure types only and writes the items of his own groups (common ones are read-only). AUDITOR reads active items only, as the API returns them. A new failure type is for every group or for one active group, fixed at creation; restore actions are common to all groups. Renaming a used item warns that old reports show the new name. The view filter (failure types only: all, general only, one group's own items) is client-side. All rules are enforced by the API.

**Parts and units tabs (`reports-redesign-parts-page`).** Parts: name, unit, group, status; view filter and name search are client-side. MANAGEMENT writes everything; an EXPERT writes his own groups' parts and may only add to the general list; AUDITOR reads active parts only (the API gives him no inactive ones). Typing a name shows similar names from every group (hint only). A manager's new general part whose name exists in groups opens the merge preview (group, unit, state, report lines) and sends exactly the previewed ids; a stale answer reloads the preview for a new confirmation. Delete is always offered (the API returns no usage for parts) and a used part is refused. Units tab: MANAGEMENT writes, AUDITOR reads, an EXPERT has no tab; rename and delete only for an unused unit.

## Failure guide and report types (`redesign-kinds-refine`)

- The failure help «؟» has a button «راهنمای بیشتر (گرافیکی)» (`FailureGuide.tsx`, no images), opened on the equipment's present state.
- Failure choices are named «شروع توقف جدید», «رفع خرابی در همین گزارش», «ادامه کار روی خرابی موجود», «رفع خرابی و راه‌اندازی تجهیز».
- The report-types page has no menu entry and no «نوع جدید» button; MANAGEMENT reaches it from a card on the settings page. The API is unchanged.

## Dashboard (`/dashboard`, `kpi-failure-screens`)

- Access (`lib/access.ts: canViewDashboard`, a convenience; the server enforces it): the statistics tabs are for MANAGEMENT, AUDITOR and EXPERT; MANAGEMENT and EXPERT also have the tab «ساعت کار من» (own hours, no 60-day limit). A USER gets the menu entry «ساعت کار من» with his own panel only.
- Tabs (`?tab=`): «نمای کلی» (the former counts of people and equipment; MANAGEMENT and AUDITOR only), «وضعیت خرابی», «تحلیل خرابی». «فعالیت‌ها», «ساعت کار», «مقایسهٔ گروه‌ها» (MANAGEMENT, AUDITOR, and an EXPERT of two or more groups).
- Filters, kept across the failure tabs: Jalali from/to (default: first day of the month five months back, to today) and group (an EXPERT is offered own groups only). An unreadable or reversed range sends no request; figures are hidden while loading or after an error.
- Help texts and the «آزمایشی» mark come from `GET /kpi/catalog`. A `null` figure is a dash. Operating time is shown in hours (an operating day is shorter than 24 h); the age of the oldest open stop is clock time. Percentages are rounded down.
- Charts are plain CSS bars (`pages/dashboard/parts.tsx`), no chart library.
- Activities: counts by kind and repair sessions (figures, by period, by group when no group is chosen); top 3/5 equipment by requested part lines.
- Hours: failure, monitoring, other and total; by period, group and person. An EXPERT is told that a person's hours cover own groups only.
- Comparison: no group filter. One bar chart per metric in one group order (most reports first); 3 groups by default or all.
- Own panel (`MyPanel.tsx`, `GET /kpi/labor/me`): default the last 60 days (the server refuses more); member, non-member and total hours, hours by period, non-member work as group, equipment code and type, counts of own reports.
