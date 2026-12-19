"""
Runtime-tunable settings (system_settings table). ONLY keys registered here exist: the API cannot
create arbitrary keys, every key has a type, hard bounds, a default and a Persian label for the
dashboard. Reads CLAMP (a garbage/out-of-range row can never weaken a policy below its floor);
writes through the API are strictly validated (out of range -> 422, never silently clamped).

`special` lists out-of-range sentinel values that are legal on purpose (REPORT_EDIT_WINDOW_HOURS: -1 = unlimited).
Not tunable here (env only): JWT secret/algorithm, cookie flags, token lifetimes.
"""
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DomainError
from app.models.system_setting import SystemSetting


@dataclass(frozen=True)
class IntSettingSpec:
    key: str
    default: int
    minimum: int
    maximum: int
    label_fa: str
    description: str
    special: tuple[int, ...] = field(default=())


PASSWORD_MIN_LENGTH = IntSettingSpec(
    "PASSWORD_MIN_LENGTH", 8, 8, 64, "حداقل طول رمز عبور",
    "Minimum password length (floor 8). Existing users below it must change password at next login.",
)
LOGIN_MAX_ATTEMPTS = IntSettingSpec(
    "LOGIN_MAX_ATTEMPTS", 5, 3, 20, "حداکثر تلاش ناموفق ورود",
    "Failed logins per username within the window before lockout.",
)
LOGIN_LOCKOUT_MINUTES = IntSettingSpec(
    "LOGIN_LOCKOUT_MINUTES", 15, 1, 1440, "مدت قفل ورود (دقیقه)",
    "Length of the failed-login counting window / lockout, in minutes.",
)
LOGIN_MAX_ATTEMPTS_PER_IP = IntSettingSpec(
    "LOGIN_MAX_ATTEMPTS_PER_IP", 0, 0, 100000, "حداکثر تلاش ناموفق به‌ازای هر IP (۰ = غیرفعال)",
    "Failed logins per client IP within the window before that IP is blocked. 0 = disabled; keep "
    "disabled until the deployment reports real client IPs, otherwise one proxy IP would lock everyone.",
)
REPORT_EDIT_WINDOW_HOURS = IntSettingSpec(
    "REPORT_EDIT_WINDOW_HOURS", 24, 0, 720, "مهلت ویرایش گزارش توسط کاربر عادی (ساعت)",
    "Hours after creation during which a USER may edit their own report. 0 = USER cannot edit; "
    "-1 = unlimited. EXPERT/MANAGEMENT editing is not limited by this setting.",
    special=(-1,),
)

DEFAULT_LABOR_MINUTES = IntSettingSpec(
    "DEFAULT_LABOR_MINUTES", 30, 1, 1440, "ساعت کار پیش‌فرض تولیدکننده گزارش (دقیقه) برای انواع گزارشِ «ساعت الزامی»",
    "Minutes pre-filled for the report's author in the labor section of a report type whose labor is REQUIRED.",
)
REPORT_USER_PARTICIPANTS_ALL_USERS = IntSettingSpec(
    "REPORT_USER_PARTICIPANTS_ALL_USERS", 0, 0, 1, "کاربر عادی می‌تواند هر کاربر سازمان را شرکت‌کننده گزارش کند (۱ = بله، ۰ = فقط اعضای گروه گزارش)",
    "1: a USER may list any active user as a report participant (e.g. a helper from another group). 0: only members of the report's group.",
)
REPORT_EXPERT_PARTICIPANTS_ALL_USERS = IntSettingSpec(
    "REPORT_EXPERT_PARTICIPANTS_ALL_USERS", 1, 0, 1, "کارشناس می‌تواند هر کاربر سازمان را شرکت‌کننده گزارش کند (۱ = بله، ۰ = فقط اعضای گروه گزارش)",
    "1: an EXPERT may list any active user as a report participant. 0: only members of the report's group. "
    "MANAGEMENT may always list any active user; USER only members of the report's group.",
)
FAVORITE_PEOPLE_MAX = IntSettingSpec(
    "FAVORITE_PEOPLE_MAX", 25, 1, 100, "حداکثر تعداد افراد ستاره‌دار هر کاربر",
    "Most colleagues one user may star in the report-entry person picker (counts only people still eligible for the user). "
    "Lowering it never deletes existing stars; it only blocks new ones.",
)

OPERATING_DAY_START_MINUTE = IntSettingSpec(
    "OPERATING_DAY_START_MINUTE", 480, 0, 1439, "شروع ساعت کاری برای محاسبهٔ توقف (دقیقه از نیمه‌شب؛ ۴۸۰ = ۰۸:۰۰)",
    "Start of the operating day, minutes after midnight Asia/Tehran (480 = 08:00). Downtime counts only inside "
    "[start, end) of every calendar day. Must stay below OPERATING_DAY_END_MINUTE.",
)
OPERATING_DAY_END_MINUTE = IntSettingSpec(
    "OPERATING_DAY_END_MINUTE", 1380, 1, 1440, "پایان ساعت کاری برای محاسبهٔ توقف (دقیقه از نیمه‌شب؛ ۱۳۸۰ = ۲۳:۰۰)",
    "End of the operating day, minutes after midnight Asia/Tehran (1380 = 23:00; 1440 = midnight). Must stay above "
    "OPERATING_DAY_START_MINUTE.",
)
FAILURE_ADVISORY_MINUTES = IntSettingSpec(
    "FAILURE_ADVISORY_MINUTES", 20, 0, 240, "آستانهٔ هشدار خرابی کوتاه (دقیقه؛ ۰ = بدون هشدار)",
    "Advisory only, never a rule: when a restored failure lasted less than this many minutes the form suggests a "
    "Monitoring report. Very short failures may still be registered and are counted. 0 = no warning.",
)

REGISTRY: dict[str, IntSettingSpec] = {
    s.key: s
    for s in (
        REPORT_EDIT_WINDOW_HOURS,
        PASSWORD_MIN_LENGTH,
        LOGIN_MAX_ATTEMPTS,
        LOGIN_LOCKOUT_MINUTES,
        LOGIN_MAX_ATTEMPTS_PER_IP,
        DEFAULT_LABOR_MINUTES,
        REPORT_USER_PARTICIPANTS_ALL_USERS,
        REPORT_EXPERT_PARTICIPANTS_ALL_USERS,
        FAVORITE_PEOPLE_MAX,
        OPERATING_DAY_START_MINUTE,
        OPERATING_DAY_END_MINUTE,
        FAILURE_ADVISORY_MINUTES,
    )
}


def resolve(spec: IntSettingSpec, raw: str | None) -> int:
    """Stored text -> effective value. Missing/garbage -> default; out of range -> clamped."""
    if raw is None:
        return spec.default
    try:
        value = int(raw.strip())
    except ValueError:
        return spec.default
    if value in spec.special:
        return value
    return max(spec.minimum, min(spec.maximum, value))


def validate(spec: IntSettingSpec, value: int) -> int:
    if value in spec.special or spec.minimum <= value <= spec.maximum:
        return value
    raise DomainError(
        "setting_out_of_range", 422,
        key=spec.key, minimum=spec.minimum, maximum=spec.maximum, special=list(spec.special),
    )


async def _raw_values(db: AsyncSession, keys: list[str]) -> dict[str, str]:
    rows = (
        await db.execute(select(SystemSetting.key, SystemSetting.value).where(SystemSetting.key.in_(keys)))
    ).all()
    return {k: v for k, v in rows}


@dataclass(frozen=True)
class AuthPolicy:
    password_min_length: int
    login_max_attempts: int
    login_lockout_minutes: int
    login_max_attempts_per_ip: int


async def get_auth_policy(db: AsyncSession) -> AuthPolicy:
    raw = await _raw_values(
        db, [PASSWORD_MIN_LENGTH.key, LOGIN_MAX_ATTEMPTS.key, LOGIN_LOCKOUT_MINUTES.key, LOGIN_MAX_ATTEMPTS_PER_IP.key]
    )
    return AuthPolicy(
        password_min_length=resolve(PASSWORD_MIN_LENGTH, raw.get(PASSWORD_MIN_LENGTH.key)),
        login_max_attempts=resolve(LOGIN_MAX_ATTEMPTS, raw.get(LOGIN_MAX_ATTEMPTS.key)),
        login_lockout_minutes=resolve(LOGIN_LOCKOUT_MINUTES, raw.get(LOGIN_LOCKOUT_MINUTES.key)),
        login_max_attempts_per_ip=resolve(LOGIN_MAX_ATTEMPTS_PER_IP, raw.get(LOGIN_MAX_ATTEMPTS_PER_IP.key)),
    )


async def get_report_edit_window_hours(db: AsyncSession) -> int | None:
    """Hours a USER may edit their own report after creation; None = unlimited (used by Phase 7)."""
    raw = (await _raw_values(db, [REPORT_EDIT_WINDOW_HOURS.key])).get(REPORT_EDIT_WINDOW_HOURS.key)
    hours = resolve(REPORT_EDIT_WINDOW_HOURS, raw)
    return None if hours == -1 else hours


@dataclass(frozen=True)
class ReportEntryPolicy:
    expert_participants_all_users: bool
    user_participants_all_users: bool
    default_labor_minutes: int


async def get_report_entry_policy(db: AsyncSession) -> ReportEntryPolicy:
    raw = await _raw_values(db, [REPORT_EXPERT_PARTICIPANTS_ALL_USERS.key, REPORT_USER_PARTICIPANTS_ALL_USERS.key, DEFAULT_LABOR_MINUTES.key])
    return ReportEntryPolicy(
        default_labor_minutes=resolve(DEFAULT_LABOR_MINUTES, raw.get(DEFAULT_LABOR_MINUTES.key)),
        user_participants_all_users=bool(resolve(REPORT_USER_PARTICIPANTS_ALL_USERS, raw.get(REPORT_USER_PARTICIPANTS_ALL_USERS.key))),
        expert_participants_all_users=bool(
            resolve(REPORT_EXPERT_PARTICIPANTS_ALL_USERS, raw.get(REPORT_EXPERT_PARTICIPANTS_ALL_USERS.key))
        ),
    )


async def get_favorite_people_max(db: AsyncSession) -> int:
    raw = (await _raw_values(db, [FAVORITE_PEOPLE_MAX.key])).get(FAVORITE_PEOPLE_MAX.key)
    return resolve(FAVORITE_PEOPLE_MAX, raw)


@dataclass(frozen=True)
class OperatingHours:
    start_minute: int  # minutes after midnight Asia/Tehran, inclusive
    end_minute: int    # minutes after midnight Asia/Tehran, exclusive (1440 = next midnight)


DEFAULT_OPERATING_HOURS = OperatingHours(OPERATING_DAY_START_MINUTE.default, OPERATING_DAY_END_MINUTE.default)


def operating_hours_from(start: int, end: int) -> OperatingHours:
    """Reads clamp each value; a pair that is not start < end (only possible through a hand-edited row) falls back to
    the defaults, so a garbage row can never make downtime zero or negative for everybody."""
    if start >= end:
        return DEFAULT_OPERATING_HOURS
    return OperatingHours(start, end)


async def get_operating_hours(db: AsyncSession) -> OperatingHours:
    raw = await _raw_values(db, [OPERATING_DAY_START_MINUTE.key, OPERATING_DAY_END_MINUTE.key])
    return operating_hours_from(
        resolve(OPERATING_DAY_START_MINUTE, raw.get(OPERATING_DAY_START_MINUTE.key)),
        resolve(OPERATING_DAY_END_MINUTE, raw.get(OPERATING_DAY_END_MINUTE.key)),
    )


async def get_failure_advisory_minutes(db: AsyncSession) -> int:
    raw = (await _raw_values(db, [FAILURE_ADVISORY_MINUTES.key])).get(FAILURE_ADVISORY_MINUTES.key)
    return resolve(FAILURE_ADVISORY_MINUTES, raw)
