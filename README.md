# EMS-Claude — Equipment Maintenance Reporting System

Equipment/maintenance activity reporting system (not a full CMMS).
**Status:** Phases 0-6 are accepted and merged into `main` (tag `phase6-accepted`). Phase 7 is in progress on
`phase7`: `7a`/`7b` (reports list and detail), the personnel phase, `7c` (authentication hardening) and the reports
redesign are accepted. Phase 8 (reporting and analytics, branch `phase8`, design in `docs/phase8-design.md`) is in
progress (dashboard built; synthetic demo data in `docs/demo-data.md`); report editing (`7d`) and soft delete (`7e`) follow it.

Project documents (synced here at the end of every phase; the project files remain the source of truth):

- `docs/ems-master-prompt.md` — governing requirements, business rules, quality standards and phase plan.
- `docs/ems-handoff.md` — current progress, accepted decisions, open questions and next steps.

## Repository layout

```
backend/   FastAPI + SQLAlchemy async + Alembic backend
frontend/  React + TypeScript + Vite + MUI (RTL, Persian)
backend/demo/  Synthetic demo data (`python -m demo`)
scripts/   Development helper scripts
docs/      Project documents (Master Prompt, Handoff) and technical docs per phase
```

## Backend quickstart

```bash
docker compose up -d                 # local Postgres (repo root)
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
alembic upgrade head                 # migrate the dev database
python -m pytest -v
```

### Tests

- `tests/test_*.py` — fast tests on in-memory SQLite (no Postgres needed).
- `tests/postgres/` — schema, migration-chain, and concurrency tests on **real
  PostgreSQL**. Enabled by `TEST_DATABASE_URL` (already in `.env.example`);
  skipped when it is unset. The database (`ems_test`) is created automatically
  and is wiped/re-migrated on every run, so its name must end with `_test`
  (enforced) — your dev database `ems_db` is never touched.

### Continuous integration

`.github/workflows/ci.yml` runs both backend suites (SQLite, PostgreSQL 16), the frontend tests (two shards) and the
production build on every pull request and on pushes to the integration branches. Results are on the pull request and in
the repository's Actions tab.

### Frontend (Phase 4b)

See `docs/frontend.md` (`npm install`, `npm run dev`, `npm test`).

### Demo data (Phase 8)

`python -m demo` builds a separate `demo_database` with synthetic history: see `docs/demo-data.md`.

### Equipment import (Phase 5)

Excel/CSV import per group with preview, error report and undo: see `docs/equipment-import.md`. Run `alembic upgrade head`
(migration `e5b8a1c3f702`).

### Report creation (Phase 6)

Create reports with server-side drafts, gap-free numbering, per-type labor rules and "general" (equipment-less) reports:
see `docs/report-creation.md` (API) and the "Report entry page" section of `docs/frontend.md`. Run `alembic upgrade head`
(migrations `f6c3d9a7b104`, `a7d4e1b8c215`, `b8e5f2a9c326`, `c9f6a3b0d437`, and `d0b8c4f1a539` for favorite people). Page: `/reports/new`.

### Reports list UI (Phase 7b)

List, detail and equipment history pages; every role lands on `/reports` (dashboard at `/dashboard`): see `docs/frontend.md`.

### Reports list/detail (Phase 7a)

Read side of reports: list with filters and cursor, detail, column registry, equipment history: see `docs/report-views.md`. No migration.

### Personnel phase (accepted, merged into `phase7`)

Sub-phase `Pa` (data foundation: optional login profile, personnel code, mobile): see `docs/personnel.md`. Run
`alembic upgrade head` (migration `e1c7b2d9f640`). Sub-phase `Pb` (management API: new people, login profiles, personnel
code / mobile / username changes, login on/off, «users without a group» alert): same document, migration `f2d8c3a1b750`. Sub-phase `Pc` (personnel import parsing and validation): same file. Sub-phase `Pd` (`/personnel/import` preview with corrections of invalid group codes, and transactional commit): same file, migration `a3e9d5b7c481`.

Sub-phase `Pe` (personnel import page `/personnel/import`, frontend only): see the «Personnel import page» section of `docs/frontend.md`.
Sub-phase `Pg` (personnel import history: batch list, a batch's people with current data, two-step cancel that removes only unused people, `CSV` problem report): see `docs/personnel.md`; migration `b4f0e6c8d592`.
Sub-phase `Pi` (personnel import: Persian column headers, names beside the codes in the preview and `CSV` report, same-name notice, Excel template in `frontend/public/`): see `docs/personnel.md`; no migration.
Sub-phase `Pj` (frontend of `Pi`: names in the lists, same-name and in-file-duplicate dialogs, «قالب Excel» download): see the «Personnel import page» section of `docs/frontend.md`; no backend change.

### Personnel import history page (phase-personnel, Ph)

Batch list, people of a batch and the two-step cancel dialog: `docs/frontend.md` («Personnel import history page»); page `/personnel/import/history` (frontend only).

### Creating people and accounts (phase-personnel, Pk)

A new-person form with an optional login account, an account for an existing person without one, and one password chooser (random, mobile, derived, manual) shared with the temporary-password dialog: `docs/frontend.md` («Creating people and accounts»). Mostly frontend, plus one small read endpoint for the same-name notice (`GET /users/same-name`, so the backend must be updated too); no migration.

### Editing people and accounts (phase-personnel, Pl)

Row-menu actions of the users page: names, personnel code and username (with a recorded reason), mobile, role change, and two separate switches (person active, sign-in on/off): `docs/frontend.md` («Editing people and accounts»). Frontend only; no migration.

### Users list (phase-personnel, Pf)

Users list with personnel-code column, group and state tags, «people without a group» first and banner, mobile numbers for MANAGEMENT only: `docs/frontend.md` («Users list») and `docs/personnel.md`. Run `alembic upgrade head` (migration `c5a1f7d3e902`, the `USER` role label becomes «تکنسین کاربر»).

### Reports redesign (`phase-reports-redesign`)

Four built-in report kinds, failure stop episodes and downtime, lists and part lines, material requests, follow-up and
account-switch protection: see `docs/report-creation.md`, `docs/report-views.md`, `docs/management-api.md` and
`docs/auth.md`. Run `alembic upgrade head` (head `f5b8d3c1a927`). The app requires a secure context (HTTPS, or
`localhost`) and a browser with Web Locks.

### Management API (Phase 4a)

Users, groups, equipment, report types and settings: see `docs/management-api.md`. Run `alembic upgrade head` after
pulling — migration `c4a9d7e2b610` normalises existing usernames/codes (and stops with a message if two differ only by case).

### Authentication (Phase 3)

See `docs/auth.md`. After `alembic upgrade head`, create the first administrator. On a host without a shell,
set `DEFAULT_ADMIN_PASSWORD` (and optionally `DEFAULT_ADMIN_USERNAME`) instead: the application creates a manager only when
the users table is empty and forces a password change at the first sign-in; remove the variables afterwards (see the
bootstrap section of `docs/auth.md`, which also describes the emergency reset). From a shell:

```bash
python -m app.cli create-user --username admin --full-name "Admin" --role MANAGEMENT
```

### One-command dev startup (WSL)

`bash scripts/dev-start.sh` checks Docker, starts Postgres (waits until
healthy), creates `.venv` / `.env` if missing, applies migrations, and opens
a shell in `backend/` with the venv active. Docker Desktop must be running.
