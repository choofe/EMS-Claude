# Statistics API (Phase 8)

Rules and definitions: `phase8-design.md`. Everything is computed on read (`backend/app/services/kpi`); no migration.

## Failure statistics (`kpi-failures`)

- `GET /kpi/catalog`: title, unit, formula, date basis and «provisional» of each metric (for the help buttons).
- `GET /kpi/failures/state?date_from&date_to&group_id&period=day|month|year`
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
