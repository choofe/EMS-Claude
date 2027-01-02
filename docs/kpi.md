# Statistics API (Phase 8)

Rules and definitions: `phase8-design.md`. Everything is computed on read (`backend/app/services/kpi`); no migration.

## Failure statistics (`kpi-failures`)

- `GET /kpi/catalog`: title, unit, formula, date basis and «provisional» of each metric (for the help buttons).
- `GET /kpi/failures/state?date_from&date_to&group_id&period=day|month|year`
- `by_group` of the state answer (`kpi-activity-screens`, for the comparison chart): per group of the scope the active equipment, failures and failures per equipment, downtime, availability, closed stops and mean stop-to-restore, by the same rules as the totals.
- `GET /kpi/failures/analysis?date_from&date_to&group_id&top=5|10&top_stop=3|5`

**Access:** `EXPERT` own groups (all of them without `group_id`), `MANAGEMENT` and `AUDITOR` everything, `USER` `403`.
A group outside the scope answers `404 group_not_found`, like a missing one.

**Dates:** `date_from` and `date_to` are Gregorian `Asia/Tehran` days, both inside the range (at most 3660 days).
Bucket keys are Jalali (`1405`, `1405-09`, `1405-09-01`); empty buckets are included. Durations are whole operating
minutes, except `open_stops.oldest.age_minutes`: elapsed clock time, non-operating hours included. `null` = no figure (zero denominator or empty sample).

**Choices that the design left open:**

- Top equipment, causes and top stops take the stops that STARTED in the range; session average and single-session share
  take the closed stops that ENDED in it.
- A stop belongs to its frozen group. The operating time of availability and `MTBF` counts the ACTIVE equipment
  currently in the group, and stops of inactive equipment are left out of these two (they still count as failures).
- `MTBF` divides by the failures that started inside the same shortened range (up to the end of the previous day).
- All «سایر» causes are one row; stops without a cause are another. List items of the same name in two groups are two rows
  (`group_id` tells them apart).
- All work sessions of a visible stop are counted, also one filed by another group after an equipment move (a number
  only: no hours, people or report).
- A closed stop without a counted session still enters the session average and share, as zero sessions.

**Known limits:** those of the design (one operating schedule; equipment added or moved during a range distorts the
denominator). All stops of a range are loaded and summed in the service, which is enough for the expected volume.

**Mutation checks** (2027-01-01, `tests/test_kpi_failures.py`, each made a test fail): stop group filter, `EXPERT`
foreign group, `EXPERT` default groups, `USER` scope, equipment group filter, inactive equipment, and for sessions the
request, deleted, participant and end filters; end-of-previous-day cut; main cause only.

Added with `by_group` (2027-01-02, each made a test fail): stop filter per group, group rows outside the scope, equipment scope.

## Activities and work hours (`kpi-activity-labor`)

- `GET /kpi/activities?date_from&date_to&group_id&period&top=3|5`: report counts by kind (`other` = manager-created, old
  types) with series and per group; repair sessions; equipment with the most requested part lines.
- `GET /kpi/labor?date_from&date_to&group_id&period`: person-minutes split into failure, monitoring and other: total,
  series, per group, per person.
- `GET /kpi/labor/me?date_from&date_to&period`: the caller's own minutes (member groups, non-member, total), the
  non-member work as group, equipment code, report type and minutes, and the counts of the reports he created.

**Access:** the first two as the failure statistics (`USER` `403`). `/labor/me` is for every signed-in role, takes no
person or group parameter, and is limited to 60 days (both ends included) for a `USER`. A `USER`'s catalog holds only
`my_hours` and `my_reports`.

**Choices that the design left open:**

- The date of every figure is the report's `event_datetime` as a Tehran day; a night session is not split.
- The series of the own panel gives member and non-member minutes per bucket (numbers only); the non-member rows carry no
  date. Membership is the current one.
- A repair session belongs to the frozen group of its REPORT here (so groups add up), while the failure analysis
  counts all sessions of a visible stop; the counts also differ by date basis (activities: date of the report; analysis: all sessions of the stops in the range), and an equipment move during a stop changes the group attribution.
- Per-group figures list every active group in scope (zeros included) and an inactive one only if it has reports.
- `EXPERT` per-person hours cover the reports of own groups only: the screen must say so.

**Mutation checks** (2027-01-01, `tests/test_kpi_activity_labor.py`, each made a test fail): group filter of hours,
counts and parts; part list kind; own person and creator filter; member split; 60-day limit; deleted reports; session
rule; `EXPERT` foreign and default groups.
