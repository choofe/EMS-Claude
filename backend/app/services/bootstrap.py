"""
Startup bootstrap (sub-phase Pm): the default administrator and the emergency reset.

Both read environment variables ONLY when the application starts (never per request) and both log without ever
writing a password. The functions take a session so tests can call them directly; `run_startup_tasks` is what the
application lifespan runs. A failure here is logged and never stops the application from starting.

Default administrator: created only when the users table is completely empty (any row, active or not, counts as
"not empty"). The password is NOT checked for strength (the table is empty, there is nothing to protect yet);
instead the sign-in is forced to change it before anything else can be done (`must_change_password`, enforced by
the API dependency layer). Once any user exists the variables are ignored.

Emergency reset: needs three variables (username, new password, a reset id). It runs once per DIFFERENT reset id;
the last applied id is stored in `system_settings` (key `EMERGENCY_RESET_LAST_ID`, not part of the editable settings
registry). Effects, in one transaction: new password, forced change, person and sign-in switched on, every session
revoked, the username's failed-attempt lockout cleared, one audit row. An unknown username records nothing, so
fixing the variable and restarting works.
"""
from collections.abc import Callable

from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import DomainError
from app.core.logging import get_logger
from app.core.normalize import canonical_username
from app.core.password_policy import MAX_PASSWORD_LENGTH
from app.core.security import ahash_password
from app.models.login_attempt import LoginAttempt
from app.models.role import Role
from app.models.system_setting import SystemSetting
from app.models.user import User
from app.services.audit import add_audit
from app.services.auth_service import revoke_all_user_tokens

logger = get_logger(__name__)

RESET_ID_KEY = "EMERGENCY_RESET_LAST_ID"
DEFAULT_ADMIN_FULL_NAME = "مدیر سامانه"


async def _lock(db: AsyncSession) -> None:
    """Serialise bootstrap between instances that start together. Transaction-scoped: released by commit/rollback.
    SQLite (dev/tests, one process) has no advisory locks and needs none."""
    if db.get_bind().dialect.name != "postgresql":
        return
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended('ems:bootstrap', 0))"))


async def ensure_default_admin(db: AsyncSession, settings: Settings | None = None) -> bool:
    """True when the administrator was created."""
    settings = settings or get_settings()
    if settings.default_admin_password is None:
        logger.info("Default administrator: DEFAULT_ADMIN_PASSWORD is not set, nothing to do.")
        return False
    try:
        username = canonical_username(settings.default_admin_username)
    except DomainError:
        logger.error("Default administrator NOT created: DEFAULT_ADMIN_USERNAME is not a valid username.")
        return False

    if len(settings.default_admin_password.get_secret_value()) > MAX_PASSWORD_LENGTH:
        # No strength check (by design), but a password the sign-in form would refuse would lock everybody out.
        logger.error("Default administrator NOT created: DEFAULT_ADMIN_PASSWORD is longer than %d characters.",
                     MAX_PASSWORD_LENGTH)
        return False

    await _lock(db)
    if (await db.execute(select(func.count()).select_from(User))).scalar_one() > 0:
        logger.info("Default administrator: users already exist, variables ignored.")
        await db.rollback()
        return False
    role = (await db.execute(select(Role).where(Role.code == "MANAGEMENT"))).scalar_one_or_none()
    if role is None:
        await db.rollback()
        logger.error("Default administrator NOT created: role MANAGEMENT is missing (migrations not applied?).")
        return False

    user = User(
        username=username, full_name=DEFAULT_ADMIN_FULL_NAME, role_id=role.id,
        hashed_password=await ahash_password(settings.default_admin_password.get_secret_value()),
        must_change_password=True, login_enabled=True,
    )
    db.add(user)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        logger.info("Default administrator: created concurrently by another instance.")
        return False
    add_audit(db, actor_id=None, action="auth.default_admin_created", entity_type="user", entity_id=user.id,
              metadata={"username": username})
    await db.commit()
    logger.warning("Default administrator %r created; a password change is required at first sign-in. "
                   "Remove DEFAULT_ADMIN_USERNAME / DEFAULT_ADMIN_PASSWORD from the environment.", username)
    return True


async def apply_emergency_reset(db: AsyncSession, settings: Settings | None = None) -> bool:
    """True when a reset was applied."""
    settings = settings or get_settings()
    username_raw, password, reset_id = (
        settings.emergency_reset_username, settings.emergency_reset_password, settings.emergency_reset_id)
    given = [v is not None for v in (username_raw, password, reset_id)]
    if not any(given):
        return False
    if not all(given):
        logger.error("Emergency reset skipped: EMERGENCY_RESET_USERNAME, EMERGENCY_RESET_PASSWORD and "
                     "EMERGENCY_RESET_ID must ALL be set.")
        return False
    try:
        username = canonical_username(username_raw)
    except DomainError:
        logger.error("Emergency reset skipped: EMERGENCY_RESET_USERNAME is not a valid username.")
        return False

    if len(password.get_secret_value()) > MAX_PASSWORD_LENGTH:
        logger.error("Emergency reset skipped: EMERGENCY_RESET_PASSWORD is longer than %d characters. "
                     "Nothing was changed or recorded.", MAX_PASSWORD_LENGTH)
        return False

    await _lock(db)
    row = (await db.execute(
        select(SystemSetting).where(SystemSetting.key == RESET_ID_KEY).with_for_update())).scalar_one_or_none()
    if row is not None and row.value == reset_id:
        await db.rollback()
        logger.info("Emergency reset: id %r was already applied, nothing to do.", reset_id)
        return False
    user = (await db.execute(
        select(User).where(User.username == username).with_for_update())).scalar_one_or_none()
    if user is None:
        await db.rollback()
        logger.error("Emergency reset skipped: no account has the username %r. Nothing was recorded.", username)
        return False

    user.hashed_password = await ahash_password(password.get_secret_value())
    user.must_change_password = True
    user.is_active = True
    user.login_enabled = True
    await revoke_all_user_tokens(db, user.id)
    await db.execute(delete(LoginAttempt).where(LoginAttempt.username == username))
    if row is None:
        db.add(SystemSetting(key=RESET_ID_KEY, value=reset_id,
                             description="Last applied emergency-reset id (Pm); not an editable setting."))
    else:
        row.value = reset_id
    add_audit(db, actor_id=None, action="auth.emergency_reset", entity_type="user", entity_id=user.id,
              metadata={"username": username, "reset_id": reset_id})
    await db.commit()
    logger.warning("Emergency reset %r applied to %r: password replaced, change required at next sign-in, "
                   "sessions ended. Remove EMERGENCY_RESET_PASSWORD from the environment.", reset_id, username)
    return True


async def run_startup_tasks(session_factory: Callable[[], AsyncSession] | None = None) -> None:
    """Default administrator first, then the emergency reset. Never raises."""
    if session_factory is None:
        from app.db.session import AsyncSessionLocal as session_factory
    for task in (ensure_default_admin, apply_emergency_reset):
        try:
            async with session_factory() as db:
                await task(db)
        except Exception:  # noqa: BLE001 — bootstrap must never keep the application from starting
            logger.exception("Startup task %s failed", task.__name__)
