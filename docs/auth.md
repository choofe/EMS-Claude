# Authentication & authorization (Phase 3)

## Design in one paragraph
Argon2id password hashes. Short-lived (15 min) JWT **access token** that carries only the user id and the user's token version (`ver`); the
caller's role, groups and flags are re-read from the database on every request (so deactivation and
role changes apply immediately). Opaque **refresh token** (7 days) in an `HttpOnly` cookie, stored only as a
SHA-256 hash, rotated on every use; reuse of an already-rotated token revokes the whole session family.
Authorization = a code-defined role→capability→scope matrix (`app/core/permissions.py`, pinned by
`tests/test_permissions.py`) applied to queries by `app/core/scoping.py`.

## Endpoints
| Method | Path | Auth | Notes |
|---|---|---|---|
| POST | `/auth/login` | – | `{username, password}` → `{access_token, expires_in, must_change_password, user}` + refresh cookie. All failures: `401 invalid_credentials`, except a switched-off sign-in (`login_enabled` false, person active) after the CORRECT password: `403 login_disabled`. Lockout: `429 too_many_attempts` + `Retry-After`. |
| POST | `/auth/refresh` | cookie + `X-Requested-With: ems-web` | Rotates the refresh token, returns a new access token. |
| POST | `/auth/logout` | cookie + `X-Requested-With: ems-web` | Revokes the session family, clears the cookie (`204`). |
| GET | `/auth/me` | Bearer | Works while a password change is pending. |
| POST | `/auth/change-password` | Bearer | `{current_password, new_password}`; ends all other sessions; returns a fresh session. `422 {code: password_policy, errors: [...]}`. |

While `must_change_password` is true, `/auth/refresh` is also refused (`401 invalid_refresh_token`, nothing is consumed):
the user logs in again (allowed) and changes the password. Login attempts for one username are serialised on PostgreSQL
(advisory lock); an attempt that arrives while another for the same username is still being processed gets
`429 too_many_attempts` with `Retry-After: 1`.

Other endpoints use `Depends(get_current_principal)` / `require_capability(Capability.X)`. While
`must_change_password` is true they answer `403 password_change_required`.

## Frontend contract
1. Keep the access token **in memory only** (never `localStorage`). Send `Authorization: Bearer <token>`.
2. On `401` or just before expiry call `/auth/refresh` with `credentials: "include"` and `X-Requested-With: ems-web`.
3. **Single-flight refresh**: never run two refreshes at once (e.g. two tabs/requests) — a second use of the same
   refresh token looks like theft and ends the session.
4. Password-policy error codes: `too_short`, `too_long`, `too_common`, `too_simple`, `same_as_username`, `same_as_current`, and (stricter rule for
   MANAGEMENT/AUDITOR, sub-phase Pm) `needs_upper`, `needs_lower`, `needs_digit`, `needs_symbol`.

## Policy and runtime settings
Defaults live in code; Management tunes them via `PUT /settings/{key}` (see `docs/management-api.md`; dashboard UI in Phase 4b).
Values are clamped to hard bounds, so a bad value can never weaken the policy below the floor.

| Key | Default | Bounds |
|---|---|---|
| `PASSWORD_MIN_LENGTH` | 8 | 8–64 |
| `LOGIN_MAX_ATTEMPTS` (per username, within the window) | 5 | 3–20 |
| `LOGIN_LOCKOUT_MINUTES` (window = lockout length) | 15 | 1–1440 |
| `LOGIN_MAX_ATTEMPTS_PER_IP` | 0 (off) | 0–100000 |

Raising `PASSWORD_MIN_LENGTH` takes effect at each user's next login: a password below the current policy sets
`must_change_password`. Env-only (not tunable at runtime): `JWT_SECRET_KEY`, `JWT_ALGORITHM`, cookie flags,
token lifetimes. In `production`/`staging` the app refuses to start with a weak/default secret or a non-Secure cookie.

## Stricter password rule for MANAGEMENT and AUDITOR (sub-phase Pm)
Ordinary accounts keep the length-and-deny-list policy (deliberately no composition rules). For accounts whose ROLE is
`MANAGEMENT` or `AUDITOR` (keyed on the role, never on a username) a password a person sets for THEIR OWN account must have
at least 10 characters (or `PASSWORD_MIN_LENGTH` when that is higher), an upper-case letter, a lower-case letter, a digit
and a symbol (a space is not a symbol). It applies to: `POST /auth/change-password` (the role is re-read under the row lock, not taken from the request's snapshot); the CLI `create-user` and any
`create_user` call with `must_change_password=false` (the person typed the final password); and sign-in: a manager whose
password is below the rule (an old account, or a person promoted from `USER`) gets `must_change_password` at the next
sign-in, like a raised minimum length. It does NOT apply to a temporary password a manager sets for someone else
(`reset-password`, create with forced change): that follows the normal rule and is replaced at first sign-in.

## Bootstrap: default administrator and emergency reset (sub-phase Pm)
Both read environment variables ONLY at application start (the `lifespan` hook; `app/services/bootstrap.py`). A failure is
logged and never stops the application. Passwords are `SecretStr` and are never logged or audited.

**Default administrator** (replaces the Phase 3 rule «no default accounts exist»): created only when the `users` table is
completely empty (any row, even an inactive person, counts as «not empty»).
* `DEFAULT_ADMIN_PASSWORD` (required to create anything) and `DEFAULT_ADMIN_USERNAME` (default `admin`).
* Role `MANAGEMENT`, display name «مدیر سامانه», no personnel code, no mobile; `must_change_password = true`.
* The password is NOT checked for strength (nothing exists to protect yet); the forced change is the safeguard: until it is
  done every endpoint except `/auth/me`, `/auth/change-password`, `/auth/logout` answers `403 password_change_required` (a test
  walks every route), and the new password must meet the stricter manager rule.
* Once any user exists the variables are ignored, but REMOVE them after the first sign-in. Between start-up and the first
  sign-in the account is guessable by anyone who knows the variables' values: sign in right after the deploy.
* A password longer than 128 characters (the sign-in limit) is refused and nothing is created (the error is logged).
* Audit `auth.default_admin_created` (username only). Several instances starting together create exactly one (advisory lock
  on PostgreSQL plus the unique username). The lock coordinates only bootstrap runs: through the application nobody can create a
  user while the table is empty (it needs a signed-in manager), but do not run the CLI `create-user` while an instance is starting
  with `DEFAULT_ADMIN_PASSWORD` on an empty database.

**Emergency reset** (lost manager access): set all three of `EMERGENCY_RESET_USERNAME`, `EMERGENCY_RESET_PASSWORD`,
`EMERGENCY_RESET_ID` and restart. It runs once per DIFFERENT reset id (the last applied id is stored in `system_settings`
under `EMERGENCY_RESET_LAST_ID`; this key is not part of the editable settings). In one transaction: new password, forced
change at next sign-in, person and sign-in switched on, every refresh token revoked (every session), the username's failed-attempt lockout cleared,
audit `auth.emergency_reset` (username and reset id, never the password). An unknown username or a partial set of variables
changes nothing and records nothing, so correcting the variable and restarting works; a password longer than 128 characters is refused the same way. Afterwards REMOVE ALL THREE variables
(`EMERGENCY_RESET_USERNAME`, `EMERGENCY_RESET_PASSWORD`, `EMERGENCY_RESET_ID`). Leaving them does no harm to the account (an already applied id is ignored at every start),
but the password would stay readable in the host's settings; to reset again use a NEW id.
**Access tokens after a reset (7c, closes the former known limit):** every event that ends all sessions of a user (sign-in switched off or on, person deactivated, admin password reset, forced change, own password change, emergency reset, «force change for everyone») bumps `users.token_version` in the same transaction that revokes the refresh tokens. An access token is accepted only if the `ver` inside it equals the stored version, so a token issued before the event is refused with `401` at once, even when the account is switched on again later. Tokens without `ver` (issued before 7c) are refused; the client refreshes. The version is per user, not per session: concurrent sessions of one user are still allowed and all end together. Sign-in locks the user row and re-checks `is_active`, `login_enabled` and the verified password hash before issuing a session, so a disable or reset that commits while the password is being verified wins. Lockout counts failures after the last success by attempt `id` (the window itself still uses timestamps), so a clock that jumps back cannot hide failures. Who can use it: whoever can edit the host's
environment variables (the host's own sign-in is the protection).

**Other recovery routes** (documented only): keep at least two managers; update the stored hash directly in the database;
the CLI (`reset-password`), not verified on Render's free plan.

## Operator CLI (run from `backend/`)
```bash
python -m app.cli create-user --username admin --full-name "Admin" --role MANAGEMENT   # prompts for password
python -m app.cli reset-password --username ali                # user must change it at next login
python -m app.cli force-password-change-all                    # EVERY active user, any password; ends all sessions
```

## Deployment notes (decide in Phase 12)
* **Same-site vs cross-site**: if frontend and API are on different *sites* (e.g. two free-tier hostnames), browsers
  may block the refresh cookie. Prefer one site (reverse-proxy `/api`, or sibling subdomains of one domain). If
  unavoidable: `REFRESH_COOKIE_SAMESITE=none` + `REFRESH_COOKIE_SECURE=true`.
* **Client IP**: behind a proxy, set `TRUST_FORWARDED_FOR=true` only with exactly one trusted proxy (the last
  `X-Forwarded-For` entry is used). Keep `LOGIN_MAX_ATTEMPTS_PER_IP=0` until real client IPs are confirmed,
  otherwise a shared proxy IP would lock everyone out.
* **Argon2 memory**: ~64 MiB per concurrent login; check against the host's RAM limit.

## Forgotten password
No email/SMS service exists in the MVP, so there is no self-service reset: a manager sets a temporary password
(`POST /users/{id}/reset-password`, UI: Users -> "تعیین رمز موقت"; CLI: `python -m app.cli reset-password`). The user must
change it at next login and all their sessions are ended. See `docs/frontend.md` for the future "request reset" page.

## Accepted risks / deferred (decided with the Supervisor or by phase)
* **Lockout can be used to annoy a known user**: anyone who knows a username can trigger a 15-minute lockout for it. This is
  the inherent cost of per-username lockout (approved). A per-IP backstop does not remove it and, behind a shared proxy,
  would make it worse — hence per-IP limiting stays off until real client IPs are confirmed (Phase 12).
* **CSRF guard** relies on the mandatory `X-Requested-With: ems-web` header (forces a CORS preflight for cross-site callers);
  the `Origin` check is an additional layer that only applies when the browser sends one.
* **Usernames are case-insensitive** (since Phase 4): stored lower-case; login and lockout lower-case the typed name, so case variants share one lockout bucket.
* **Proxy depth**: `TRUST_FORWARDED_FOR` assumes exactly one trusted proxy. A `TRUSTED_PROXY_COUNT` setting is a Phase 12 task once the hosting topology is known.

## Assumptions to confirm
* `USER` export scope is `OWN` (spec s.24 text) although the s.12 table cell reads "NO*". One line in `permissions.py` + one pinned test.
* Group membership is honoured even if the group was later deactivated (history stays visible to its members).
* Soft-deleted reports are not filtered by the scoping helpers; hiding them from non-Management is Phase 7.

**Lock order (7c review, F-01).** Every operation that touches a user's refresh tokens takes the USER row lock first and the refresh-token rows after: refresh rotation and logout (`_lock_user_then_token`), sign-in, own password change, and every session-ending operation (their first statement on the user row is a `FOR UPDATE` or the `UPDATE users` of `revoke_all_user_tokens`). Under `READ COMMITTED` the opposite order let a replacement token inserted by a refresh escape the `UPDATE refresh_tokens ... WHERE revoked_at IS NULL` of a concurrent reset/disable/deactivation (its snapshot predates the insert), and could also deadlock (the new row's foreign key needs a share lock on the user row). Proved with two real transactions in `tests/postgres/test_refresh_vs_revocation_pg.py`. New code that revokes or rotates tokens must keep this order; bulk statements (`force_password_change_all`) update the users first as well.

**Deployment requirement (7c review, A-01).** The token version is a contract between every reader (token validation) and every writer (session-ending operations) of the same database and signing key. An instance running pre-7c code ignores `ver` and does not bump `token_version` when it ends sessions. Therefore: do not run pre-7c and 7c instances side by side. Stop the old instances, run `alembic upgrade head`, start only 7c instances (a single-container host such as the Dry Run must not keep the old container serving during the switch). If an old instance may have ended sessions after the migration ran, run once after the cut-over `UPDATE users SET token_version = token_version + 1;` (every access token becomes invalid; clients refresh transparently).

**Rollback (7c review, A-02).** `alembic downgrade d6b2a8c4e013 -> c5a1f7d3e902` drops `users.token_version`, and upgrading again restarts every version at 0, so an access token of version 0 that was refused before the rollback would be accepted again while it is still unexpired under the same `JWT_SECRET_KEY`. Procedure for a rollback or a downgrade/upgrade cycle: stop the application; downgrade; deploy the old code if needed; before 7c traffic resumes EITHER wait at least `ACCESS_TOKEN_EXPIRE_MINUTES` + `JWT_LEEWAY_SECONDS` after the last 7c instance stopped, OR change `JWT_SECRET_KEY` (all access tokens die; refresh tokens are unaffected). Refresh tokens live in the database and are not affected by the rollback.

## Another account in the same browser

The refresh cookie is shared by all tabs, so a tab left open by one person could act as the next one. The web app
(`lib/tabSession.ts`, `api/http.ts`) keeps only the id of the cookie's owner in `localStorage` (`ems.sessionUser`,
`0` after sign-out):

- login, refresh, password change and logout run one at a time across tabs (Web Locks). The record (and a renewed
  token) is committed while the lock is held, so it follows the cookie. No call goes around the lock;
- without Web Locks or outside a secure context the app is blocked with an explanation: no session is opened;
- after a sign-out only an explicit sign-in opens a session again: a renewal or password change that was queued or on
  its way is refused or discarded, and a page load does not renew;
- a successful login, refresh or password-change answer must carry a token and a user id; otherwise the record is set
  to signed out;
- a request whose tab changed accounts while it was on its way is neither renewed nor repeated;

| Tab state | Cookie calls it may make |
|---|---|
| anonymous | login; refresh (not after a sign-out) |
| signed in | refresh, password change, logout |
| signing out | refresh (for its own clean-up), logout |
| replaced by a notice | none from the page |

- the record is compared on `storage`, focus and visibility events and before every authenticated or cookie request; a
  renewed token of another user is discarded and the failed request is not repeated;
- a tab that no longer matches is replaced by a message with one button back to the start page. It sends no request
  (drafts included) and writes no local report copy;
- a tab that is signing out stays bound to its account: only its draft clean-up and its logout may be sent, and another
  sign-in stops them;
- if `localStorage` cannot be written or read, the app is blocked with an explanation, and no session is opened.

Limits: this is a client-side rule for shared devices, not an authorization control. It stops new requests; a request
already on its way still completes under the account that sent it. Until another person signs in, anyone at an open tab
acts as its owner.

### Browser and connection requirements

- HTTPS in production (`http://localhost` also counts as secure, for development). Opening a development server by a
  LAN address over plain HTTP, for example from a phone, is blocked.
- Chrome or Edge 69+, Firefox 96+, Safari 15.4+ (Web Locks), with site storage allowed.
