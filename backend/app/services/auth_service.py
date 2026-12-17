"""
Authentication logic: login with lockout, session issuing, refresh-token
rotation with replay detection, password change.

Transaction convention: functions here COMMIT themselves where an outcome
must survive an exception raised right after (failed-login records, replay
revocations). Errors are domain exceptions; the API layer maps them to HTTP.
"""
import math
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.normalize import login_username
from app.core.password_policy import requires_strict_password, validate_password
from app.core.permissions import Principal
from app.core.security import (
    ahash_password,
    as_utc,
    averify_dummy,
    averify_password,
    create_access_token,
    hash_refresh_token,
    new_family_id,
    new_refresh_token,
    password_needs_rehash,
    utcnow,
)
from app.models.login_attempt import LoginAttempt
from app.models.refresh_token import RefreshToken
from app.models.role import Role
from app.models.user import User
from app.models.user_group import UserGroup
from app.services.audit import add_audit
from app.services.runtime_settings import AuthPolicy, get_auth_policy


class AuthError(Exception):
    """Base for all expected authentication failures."""


class InvalidCredentials(AuthError):
    pass


class AccountBlocked(AuthError):
    """Correct password, but the profile's sign-in switch is off (7c). Raised ONLY after the password was verified,
    so it tells nobody anything they could not already prove by knowing the password."""


class TooManyAttempts(AuthError):
    def __init__(self, retry_after: int):
        super().__init__("too_many_attempts")
        self.retry_after = retry_after


class InvalidRefreshToken(AuthError):
    pass


class PasswordPolicyError(AuthError):
    def __init__(self, errors: list[str]):
        super().__init__("password_policy")
        self.errors = errors


@dataclass(frozen=True)
class Session:
    access_token: str
    expires_in: int
    refresh_token: str
    refresh_expires_at: datetime


# --- principal loading ---------------------------------------------------

async def load_principal(db: AsyncSession, user_id: int, token_version: int | None = None) -> Principal | None:
    """Fresh from the DB every time. None if the user is missing or inactive.
    Also None for a person without a login profile (no credentials, no role) or with login_enabled false:
    the inner join on Role already drops role-less rows, the other guards are explicit.
    With `token_version` (an access token's claim) the row must also carry exactly that version (7c).
    Group memberships are loaded regardless of groups.is_active so that history
    of a deactivated group stays visible to its members (spec section 26)."""
    query = (
        select(User, Role)
        .join(Role, Role.id == User.role_id)
        .where(User.id == user_id, User.is_active.is_(True), User.login_enabled.is_(True),
               User.username.is_not(None), User.hashed_password.is_not(None))
    )
    if token_version is not None:
        query = query.where(User.token_version == token_version)
    row = (await db.execute(query)).first()
    if row is None:
        return None
    user, role = row
    group_ids = (
        await db.execute(select(UserGroup.group_id).where(UserGroup.user_id == user_id))
    ).scalars().all()
    return Principal(
        user_id=user.id,
        username=user.username,
        full_name=user.full_name,
        role_code=role.code,
        role_label_fa=role.label_fa,
        group_ids=frozenset(group_ids),
        must_change_password=user.must_change_password,
    )


# --- lockout -------------------------------------------------------------

async def _acquire_attempt_lock(db: AsyncSession, username: str) -> None:
    """Serialise login attempts per username so the lockout count cannot be raced.

    Without this, N parallel requests all read "fewer than max failures" before any
    of them commits its own failure, and all N reach password verification. On
    PostgreSQL we take a transaction-scoped advisory lock keyed by the username; it is
    released by the commit in _record_attempt (or the rollback when the request ends).
    try-lock: if another attempt for the SAME username is in flight we answer 429
    immediately instead of queueing, so a flood against one name cannot pin the whole
    DB connection pool. Identical for real and non-existent usernames.
    SQLite (dev/tests, single process) has no advisory locks and needs none."""
    if db.get_bind().dialect.name != "postgresql":
        return
    got = (
        await db.execute(
            text("SELECT pg_try_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"ems:login:{username}"},
        )
    ).scalar_one()
    if not got:
        raise TooManyAttempts(retry_after=1)


async def _check_lockout(
    db: AsyncSession, username: str, ip: str | None, policy: AuthPolicy, now: datetime
) -> None:
    window = timedelta(minutes=policy.login_lockout_minutes)
    cutoff = now - window

    # ORDER by id, not by timestamp: attempts are numbered by the database in the order they were written, while a
    # timestamp comes from the application clock, which can jump back (7c). The time window still uses timestamps.
    last_success_id = (
        await db.execute(
            select(func.max(LoginAttempt.id)).where(
                LoginAttempt.username == username,
                LoginAttempt.success.is_(True),
            )
        )
    ).scalar_one()
    failure_query = select(LoginAttempt.attempted_at).where(
        LoginAttempt.username == username,
        LoginAttempt.success.is_(False),
        LoginAttempt.attempted_at > cutoff,
    )
    if last_success_id is not None:
        failure_query = failure_query.where(LoginAttempt.id > last_success_id)
    # The success is found by id ALONE (a success whose timestamp is older than the window is still the boundary, F-02).
    # The failures that count are those after it by id and inside the window by time; to find when the lock ends they
    # are sorted by TIMESTAMP, because expiry is a matter of time, not of insertion order (F-03).
    failures = sorted(as_utc(t) for t in (await db.execute(failure_query)).scalars())
    if len(failures) >= policy.login_max_attempts:
        # Lock lifts when enough old failures age out of the window.
        unlock_at = failures[len(failures) - policy.login_max_attempts] + window
        raise TooManyAttempts(max(1, math.ceil((unlock_at - now).total_seconds())))

    if ip and policy.login_max_attempts_per_ip > 0:
        ip_failures = (
            await db.execute(
                select(func.count())
                .select_from(LoginAttempt)
                .where(
                    LoginAttempt.ip == ip,
                    LoginAttempt.success.is_(False),
                    LoginAttempt.attempted_at > cutoff,
                )
            )
        ).scalar_one()
        if ip_failures >= policy.login_max_attempts_per_ip:
            raise TooManyAttempts(int(window.total_seconds()))


async def _record_attempt(
    db: AsyncSession, username: str, ip: str | None, success: bool, now: datetime
) -> None:
    db.add(LoginAttempt(username=username, ip=ip, success=success, attempted_at=now))
    await db.commit()


# --- sessions ------------------------------------------------------------

async def _issue_session(
    db: AsyncSession, user_id: int, family_id: str | None = None, now: datetime | None = None
) -> Session:
    """Adds a new refresh-token row (caller commits)."""
    settings = get_settings()
    now = now or utcnow()
    # Read from the database (a column select, never the cached ORM object): revoke_all_user_tokens bumps it in SQL.
    version = (await db.execute(select(User.token_version).where(User.id == user_id))).scalar_one()
    access, expires_in = create_access_token(user_id, now, token_version=version)
    raw = new_refresh_token()
    expires_at = now + timedelta(days=settings.refresh_token_expire_days)
    db.add(
        RefreshToken(
            user_id=user_id,
            family_id=family_id or new_family_id(),
            token_hash=hash_refresh_token(raw),
            expires_at=expires_at,
        )
    )
    return Session(access, expires_in, raw, expires_at)


async def _lock_user_then_token(db: AsyncSession, token_hash: str) -> RefreshToken | None:
    """The ONE lock order for everything that touches a user's refresh tokens (7c, review F-01): the USER row first,
    the refresh-token rows after. The token is looked up unlocked only to learn its owner, the owner row is locked,
    and the token is then re-read with populate_existing, so the decision is made on committed, current state.

    Why: an operation that ends all sessions updates the user row and then revokes the user's token rows with one
    UPDATE. If a refresh held a token row without the user row, that UPDATE would wait for it and its snapshot would
    not contain the replacement token the refresh inserts, so the new token survived the revocation; with the user
    row taken in the opposite order the two transactions could also deadlock (the replacement's foreign key needs a
    share lock on the user row). Taking the user row first makes the refresh and every session-ending operation
    strictly sequential: one sees the other's committed result."""
    owner = (await db.execute(select(RefreshToken.user_id).where(RefreshToken.token_hash == token_hash))).scalar_one_or_none()
    if owner is None:
        return None
    await db.execute(select(User.id).where(User.id == owner).with_for_update())
    return (
        await db.execute(
            select(RefreshToken).where(RefreshToken.token_hash == token_hash)
            .with_for_update().execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()


async def revoke_all_user_tokens(db: AsyncSession, user_id: int, now: datetime | None = None) -> None:
    """Ends every session of the user: refresh tokens are revoked and the token version is bumped, so access tokens
    issued before this call are refused too (they would otherwise live on until they expire, and come back to life if
    the account is switched on again).

    Lock order contract (see _lock_user_then_token): the first statement UPDATEs the user row, which takes its row lock
    BEFORE any refresh-token row is touched, and a refresh holds the user row for its whole rotation. The caller
    commits; the version bump and the revocation always share that one transaction."""
    await db.execute(update(User).where(User.id == user_id).values(token_version=User.token_version + 1))
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now or utcnow())
    )


async def _revoke_family(db: AsyncSession, family_id: str, now: datetime) -> None:
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )


# --- login ---------------------------------------------------------------

async def login(
    db: AsyncSession, username: str, password: str, ip: str | None
) -> tuple[Principal, Session]:
    username = login_username(username)
    now = utcnow()
    policy = await get_auth_policy(db)

    await _acquire_attempt_lock(db, username)
    await _check_lockout(db, username, ip, policy, now)

    user = (await db.execute(select(User).where(User.username == username))).scalar_one_or_none()
    blocked = False
    if user is None or user.hashed_password is None:
        await averify_dummy(password)  # same cost as a real check -> no timing oracle
        ok = False
    else:
        password_ok = await averify_password(user.hashed_password, password)
        ok = password_ok and user.is_active and user.login_enabled
        blocked = password_ok and user.is_active and not user.login_enabled

    if not ok:
        await _record_attempt(db, username, ip, False, now)
        if blocked:
            raise AccountBlocked()
        raise InvalidCredentials()

    assert user is not None
    verified_hash = user.hashed_password
    # The password check above took a while and ran without a row lock. Lock the row and look at its CURRENT state
    # before a session exists: an administrator may have switched the login off, deactivated the person or changed the
    # password in between. Disable/enable/reset all lock the same row, so from here until the commit below they wait
    # for us, and their own revoke_all_user_tokens then covers the session issued here (7c).
    user = (
        await db.execute(select(User).where(User.id == user.id).with_for_update()
                         .execution_options(populate_existing=True))
    ).scalar_one_or_none()
    if user is None or not user.is_active or not user.login_enabled or user.hashed_password != verified_hash:
        still_blocked = user is not None and user.is_active and not user.login_enabled \
            and user.hashed_password == verified_hash
        await _record_attempt(db, username, ip, False, now)  # commits; releases the locks
        raise AccountBlocked() if still_blocked else InvalidCredentials()
    db.add(LoginAttempt(username=username, ip=ip, success=True, attempted_at=now))  # committed with the session

    if password_needs_rehash(user.hashed_password):
        user.hashed_password = await ahash_password(password)

    forced = False
    # MANAGEMENT/AUDITOR passwords must meet the stricter rule (Pm). Checked here too, so a person promoted to one of
    # these roles, or a manager whose password predates the rule, is sent to the change-password screen at sign-in.
    role_code = (await db.execute(select(Role.code).where(Role.id == user.role_id))).scalar_one_or_none()
    if not user.must_change_password and validate_password(
        password, username=user.username, min_length=policy.password_min_length,
        strict=requires_strict_password(role_code),
    ):
        # Password no longer satisfies the CURRENT policy (e.g. minimum was raised).
        user.must_change_password = True
        forced = True

    session = await _issue_session(db, user.id, now=now)
    add_audit(db, actor_id=user.id, action="auth.login", entity_type="user", entity_id=user.id,
              metadata={"ip": ip})
    if forced:
        add_audit(db, actor_id=None, action="auth.password_change_required", entity_type="user",
                  entity_id=user.id, metadata={"reason": "password_below_current_policy"})
    await db.commit()

    principal = await load_principal(db, user.id)
    assert principal is not None
    return principal, session


# --- refresh / logout ----------------------------------------------------

async def rotate_refresh_token(db: AsyncSession, raw: str | None) -> tuple[Principal, Session]:
    if not raw:
        raise InvalidRefreshToken()
    now = utcnow()
    # The user row lock (taken first) serialises concurrent use of the same token on PostgreSQL: the second caller
    # waits, then sees used_at set and is treated as a replay; it also serialises refresh against every
    # session-ending operation (F-01).
    token = await _lock_user_then_token(db, hash_refresh_token(raw))
    if token is None:
        await db.rollback()
        raise InvalidRefreshToken()

    if token.revoked_at is not None:
        await db.rollback()
        raise InvalidRefreshToken()

    if token.used_at is not None:
        # A rotated-away token came back: assume it was stolen. Kill the family.
        await _revoke_family(db, token.family_id, now)
        add_audit(db, actor_id=None, action="auth.refresh_reuse_detected", entity_type="user",
                  entity_id=token.user_id, metadata={"family_id": token.family_id})
        await db.commit()
        raise InvalidRefreshToken()

    if as_utc(token.expires_at) <= now:
        await db.rollback()
        raise InvalidRefreshToken()

    principal = await load_principal(db, token.user_id)
    if principal is None:  # user deactivated since
        await _revoke_family(db, token.family_id, now)
        await db.commit()
        raise InvalidRefreshToken()

    if principal.must_change_password:
        # While a password change is pending the account may only change its password or log
        # out; it must not keep a session alive by refreshing. Nothing is consumed or revoked:
        # the user simply logs in again (login is allowed) and changes the password.
        await db.rollback()
        raise InvalidRefreshToken()

    token.used_at = now
    session = await _issue_session(db, token.user_id, family_id=token.family_id, now=now)
    await db.commit()
    return principal, session


async def logout(db: AsyncSession, raw: str | None) -> None:
    if not raw:
        return
    token = await _lock_user_then_token(db, hash_refresh_token(raw))  # same order: a refresh of this session cannot outrun us
    if token is not None:
        await _revoke_family(db, token.family_id, utcnow())
    await db.commit()


# --- password change -----------------------------------------------------

async def change_password(
    db: AsyncSession, principal: Principal, current_password: str, new_password: str, ip: str | None
) -> tuple[Principal, Session]:
    now = utcnow()
    policy = await get_auth_policy(db)
    # Same lockout as login: a stolen access token must not become a free
    # oracle for guessing the current password.
    await _acquire_attempt_lock(db, principal.username)
    await _check_lockout(db, principal.username, ip, policy, now)

    # Row lock + active re-check inside this transaction: an account deactivated after the
    # request authenticated must not get a password change or a fresh session.
    user = (
        await db.execute(select(User).where(User.id == principal.user_id).with_for_update())
    ).scalar_one_or_none()
    if user is None or not user.is_active or not user.login_enabled or user.hashed_password is None:
        await db.rollback()
        raise InvalidCredentials()
    verified_hash = user.hashed_password
    ok = await averify_password(verified_hash, current_password)
    await _record_attempt(db, principal.username, ip, ok, now)  # COMMITS: the row lock above is gone from here on
    if not ok:
        raise InvalidCredentials()

    # Lock again and read the CURRENT state: the `principal` is a snapshot from the start of the request and the role
    # decides which password rule applies (Pm). A concurrent role change must either be visible here or wait until our
    # transaction ends; the same lock also keeps the password we verified from being replaced under us.
    row = (
        await db.execute(
            select(User, Role.code).join(Role, Role.id == User.role_id)
            .where(User.id == principal.user_id).with_for_update(of=User)
        )
    ).first()
    if row is None or not row[0].is_active or not row[0].login_enabled or row[0].hashed_password != verified_hash:
        await db.rollback()
        raise InvalidCredentials()
    user, current_role_code = row

    errors = validate_password(
        new_password, username=user.username, min_length=policy.password_min_length,
        strict=requires_strict_password(current_role_code),
    )
    if new_password == current_password:
        errors.append("same_as_current")
    if errors:
        raise PasswordPolicyError(errors)

    user.hashed_password = await ahash_password(new_password)
    user.must_change_password = False
    await revoke_all_user_tokens(db, user.id, now)  # every other session is logged out
    session = await _issue_session(db, user.id, now=now)
    add_audit(db, actor_id=user.id, action="auth.password_change", entity_type="user", entity_id=user.id)
    await db.commit()

    fresh = await load_principal(db, user.id)
    if fresh is None:  # cannot happen: row was locked and active; fail safe rather than assert
        raise InvalidCredentials()
    return fresh, session
