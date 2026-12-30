# Management API (Phase 4a)

All endpoints need `Authorization: Bearer <access token>` and a completed password change. Errors are
`{"detail": "<code>"}` or `{"detail": {"code": "<code>", ...}}` (stable codes for the frontend). Lists are
`{items, total, limit, offset}` with `limit` 1-100 (default 50), `offset` 0-100000. Nothing is ever hard-deleted
(single exception: undoing an equipment import that has no reports, `docs/equipment-import.md`): "delete" = deactivate (soft delete). Every write is audited with old/new values; passwords never appear in audit rows.

## Who can do what
| Area | Read | Write |
|---|---|---|
| Users | MANAGEMENT, AUDITOR | MANAGEMENT |
| Groups | everyone: own ACTIVE groups; MANAGEMENT/AUDITOR: all (+`include_inactive`) | MANAGEMENT |
| Equipment | everyone: ACTIVE equipment of own groups; MANAGEMENT/AUDITOR: all | MANAGEMENT |
| Report types | every role (active only); MANAGEMENT also `include_inactive` | MANAGEMENT |
| Settings | MANAGEMENT | MANAGEMENT (AUDITOR has no settings access) |

Out-of-scope objects answer exactly like missing ones (`404`, same body) — no existence oracle.

## Endpoints
**Users** — `GET /users` (`q`, `role_code`, `is_active`, `group_id`) · `POST /users` · `GET|PATCH /users/{id}` (full_name, role_code)
· `POST /users/{id}/deactivate|activate` · `PUT /users/{id}/groups` (replaces the set) · `POST /users/{id}/reset-password`
· `POST /users/{id}/force-password-change` · `POST /users/force-password-change-all` (every active user, ends all sessions).
**Groups** — `GET|POST /groups` · `GET|PATCH /groups/{id}` (name, description) · `POST /groups/{id}/deactivate|activate`.
**Equipment** — `GET|POST /equipment` (`q`, `group_id`, `is_active`, `stopped`; every item carries `is_stopped`: a failure episode is open now) · `GET|PATCH /equipment/{id}` (description)
· `POST /equipment/{id}/move` · `POST /equipment/{id}/deactivate|activate`.
**Equipment import (Phase 5)** — `POST /equipment/import/preview|commit` · `GET /equipment/import/template|batches` · `POST /equipment/import/batches/{id}/undo` — see `docs/equipment-import.md`.
**Report types** — `GET|POST /report-types` · `PATCH /report-types/{id}` (name_fa, is_failure) · `POST /report-types/{id}/deactivate|activate`.
**Settings** — `GET /settings` · `PUT /settings/{key}` `{"value": <int>}`.

## Rules (all enforced server-side and tested)
* **Canonical identifiers** (`app/core/normalize.py`, plus DB `CHECK` constraints): usernames lower-case `a-z 0-9 . _ -` (3-64);
  equipment codes UPPER-case `A-Z 0-9 . _ / -` (1-64, no spaces); group codes `A-Z0-9` starting with a letter (2-16);
  report-type codes `A-Z0-9_`. Uniqueness is therefore case-insensitive. Login lower-cases the typed username.
* **Immutable**: group `code`, equipment `equipment_code`, report-type `code` (unknown/immutable fields in a body -> `422`).
* **Users**: you cannot deactivate yourself, change your own role, or reset your own password through the admin API
  (`use_change_password_endpoint`). At least one active MANAGEMENT always remains (`last_management`), even under
  concurrent requests (row locks). Deactivation ends sessions immediately. Admin-set/reset passwords default to
  `must_change_password=true`. New group memberships must be in ACTIVE groups; leaving an inactive group is allowed.
* **Groups**: cannot be deactivated while they hold ACTIVE equipment (`group_has_active_equipment`, with `count`).
  Equipment cannot be created/moved/reactivated into an inactive group (`group_inactive`).
* **Equipment move** is audited (`equipment.move`: from/to group). Existing reports keep their frozen `reports.group_id`.
* **Report types**: built-in kinds (`is_system`) cannot be deactivated and only their `help_fa` can change (`system_report_type_locked`); `is_failure` cannot change once any report uses the type (`report_type_in_use`); create a new type instead.
* **Null fields**: an explicit JSON `null` for a non-nullable field (group `name`, report-type `name_fa`/`is_failure`) is `422`; only `description` fields are nullable (null clears them).
* **Settings**: writing the value a setting already has is a no-op (no audit row, `updated_by` unchanged); only registered keys; out-of-range values are rejected, never clamped. Reads clamp, so a damaged row can
  never weaken a policy.

| Key | Default | Allowed |
|---|---|---|
| `REPORT_EDIT_WINDOW_HOURS` | 24 | 0-720, **-1 = unlimited**, 0 = USER cannot edit |
| `PASSWORD_MIN_LENGTH` | 8 | 8-64 |
| `LOGIN_MAX_ATTEMPTS` | 5 | 3-20 |
| `LOGIN_LOCKOUT_MINUTES` | 15 | 1-1440 |
| `LOGIN_MAX_ATTEMPTS_PER_IP` | 0 (off) | 0-100000 |

## Failure-type and restore-action lists (redesign-lists)
See `docs/report-creation.md`, section «Failure causes and restore actions». Endpoints `/failure-types` and `/restore-actions` (read: every role; write: `MANAGEMENT`, and for `/failure-types` also an EXPERT on the items of their own groups: all-groups items are `403`, other groups' items `404`; a name is unique inside a group and against the all-groups items, so two groups may each use it (migration `a3f7c1d9b265`); `include_inactive` and `usage_count` apply to the items the caller may write). The two GET endpoints are the exception to the `{items, total, limit, offset}` list shape: they return a plain, unpaginated JSON array (the lists are small), so clients must not expect an `items` field.

## Units and consumable parts (redesign-parts-lists)
Migration `b4d8e2f6a931`. No stock, price or purchasing data. Report lines that use these lists: `redesign-parts-lines` (`docs/report-creation.md`), migration `c1e5f7a9d360`.

| Endpoint | Who |
|---|---|
| `GET /units` | every role; `include_inactive` and `usage_count` only for `MANAGEMENT` |
| `POST /units`, `PATCH`/`DELETE /units/{id}`, `POST /units/{id}/(de)activate` | `MANAGEMENT` |
| `GET /parts?group_id=&source=all\|group\|general&q=&include_inactive=` | every role: general parts plus own groups (`MANAGEMENT`, `AUDITOR`: all) |
| `GET /parts/merge-preview?name=` | `MANAGEMENT`; the group parts of this name with `usage_count` (report lines); `part_name_taken` if a general part already has it |
| `GET /parts/similar?name=` | `parts.edit`; searches the general list and EVERY group (up to 10); returns only `name`, `group_id`, `group_code`, `unit_name`, `is_active` |
| `POST /parts` (`name`, `unit_id`, `group_id` null = general) | `MANAGEMENT`; `EXPERT` for own groups and the general list |
| `PATCH /parts/{id}` (`name`, `unit_id`), `DELETE`, `POST /parts/{id}/(de)activate` | `MANAGEMENT`; `EXPERT` own groups only (general `403`, other groups `404`) |

Rules: a part name (at most 80) is unique inside a group and among general parts, and a group part never repeats a general name or the reverse (`part_name_taken`); two groups may share a name; a part never changes group. A unit (at most 30) that any part references cannot be renamed or deleted (`unit_in_use`), only deactivated; an inactive unit cannot be chosen (`unit_inactive`). Like the other list endpoints, the two `GET`s return plain arrays. The downgrade refuses while either list has entries.

A part used on a report line cannot be deleted (`part_in_use`), only deactivated; units count report lines as references too, and `usage_count` of a unit includes them.

**Merge into general (`MANAGEMENT`).** `POST /parts` with `group_id` null and a name that group parts have answers `part_merge_required`. Show the preview, then send the same request with `merge_part_ids` = exactly the previewed ids; any difference answers `part_merge_stale` (preview again). In one transaction the general part is created, the report lines of those parts move to it (each line keeps its own unit), the group parts are deleted (inactive ones too) and `part.merge` is audited. Irreversible. «سایر» lines are not moved; a draft holding a deleted part must pick again. Renaming an existing general part to a group part's name is still refused.

## Notes for later phases
* Phase 6 report creation must take a SHARE lock on the report-type row (and on the equipment's group) before inserting, mirroring
  the FOR UPDATE locks used here, so `is_failure` flips and group deactivation cannot interleave with report creation.
* Phase 7 reads `get_report_edit_window_hours(db)`: `None` = unlimited.
* Migration `c4a9d7e2b610` lower-cases usernames and upper-cases codes of existing rows; it STOPS (changing nothing) if two
  rows differ only by case.
