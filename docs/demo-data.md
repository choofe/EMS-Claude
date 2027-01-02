# Demo data (`kpi-demo-data`)

Synthetic history of seven groups (188 equipment) for showing the dashboard. Everything except the people's names is
invented. The script writes through the application services, so numbering, stop rules and permissions hold.

## Run (from `backend/`, virtualenv active, Postgres up)

```bash
python -m demo                              # made-up people
python -m demo --names ~/directory.json     # names and groups from a local file
```

It asks for one password, used by **all** demo accounts (10+ characters with upper, lower, digit, symbol; or set
`DEMO_PASSWORD`), creates `demo_database` beside the `DATABASE_URL` database if missing, migrates it, fills it and
prints the accounts (`admin`, `auditor`, `e<code>` experts, `u<code>` technicians). It takes about a minute or less.

To use it, start the backend with the same `DATABASE_URL`, database name `demo_database`.

Options: `--days` (default 180, up to yesterday), `--seed` (default 1), `--url` (another target).

For a different picture, run again with another `--seed` into an empty database: events change; people, usernames and
equipment stay.

Again from scratch: drop the database first (`docker compose exec postgres dropdb -U ems_user demo_database`).

## Safety

- A database with any row in `users`, `groups`, `equipment` or `reports` is refused before it is migrated. There is no
  force or wipe option.
- **Never commit the names file** (`directory.json` is in `.gitignore`; the repository is public).
- One shared password: on a public host, treat every demo account as known to whoever has it.

## Hosted database

Create an EMPTY database at the provider and pass its connection string: `python -m demo --url "postgres://…"`
(`sslmode` is accepted). Seeding over the network makes many round trips and is much slower; seeding locally and
copying with `pg_dump` / `pg_restore` (`--no-owner`) is the better way.

## Input file

`people[]`: `id`, `name`, `isActive`, `Personnel_ID` (a code that is not a number gets a random one).
`memberships[]`: `personId`, `groupId` — `escalators`, `elevators`, `doors`, `spider-lifts` (BMU), `central-workshop`
(PA), `vehicle-workshop` (VEH), `fcm`, and `management`, `experts`, `administration` (the first becomes the auditor).
Mobile numbers are always random. VEH members are members of FCM too. An expert's technical
memberships are the groups he answers for; if no expert has any, the groups are shared out. A manager may have groups.

## Limits

- List items, stops and audit rows carry the time of seeding in their `created_at`; report, event and follow-up times
  are in the past.
- The same `--seed`, day and input give the same data (ids and password hashes aside).
