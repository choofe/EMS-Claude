"""Management view/update of the registered runtime settings. Every change is audited with old and new value."""
from datetime import datetime

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DomainError
from app.models.system_setting import SystemSetting
from app.services.audit import add_audit
from app.services.runtime_settings import (
    OPERATING_DAY_END_MINUTE, OPERATING_DAY_START_MINUTE, REGISTRY, IntSettingSpec, resolve, validate,
)


def _entry(spec: IntSettingSpec, row: SystemSetting | None) -> dict:
    return {
        "key": spec.key,
        "label_fa": spec.label_fa,
        "description": spec.description,
        "value": resolve(spec, row.value if row else None),
        "default": spec.default,
        "minimum": spec.minimum,
        "maximum": spec.maximum,
        "special_values": list(spec.special),
        "is_default": row is None,
        "updated_at": row.updated_at if row else None,
        "updated_by": row.updated_by if row else None,
    }


async def list_settings(db: AsyncSession) -> list[dict]:
    rows = {r.key: r for r in (await db.execute(select(SystemSetting).where(SystemSetting.key.in_(list(REGISTRY))))).scalars()}
    return [_entry(spec, rows.get(spec.key)) for spec in REGISTRY.values()]


async def update_setting(db: AsyncSession, *, actor_id: int, key: str, value: int) -> dict:
    spec = REGISTRY.get(key)
    if spec is None:
        raise DomainError("setting_not_found", 404)
    validate(spec, value)
    if key in (OPERATING_DAY_START_MINUTE.key, OPERATING_DAY_END_MINUTE.key):
        await _check_operating_pair(db, key, value)
    row = (await db.execute(select(SystemSetting).where(SystemSetting.key == key).with_for_update())).scalar_one_or_none()
    old = resolve(spec, row.value if row else None)
    if old == value:  # nothing changes: no write, no updated_by bump, no audit event
        return _entry(spec, row)
    if row is None:
        row = SystemSetting(key=key, value=str(value), description=spec.description, updated_by=actor_id)
        db.add(row)
    else:
        row.value = str(value)
        row.updated_by = actor_id
    add_audit(db, actor_id=actor_id, action="setting.update", entity_type="system_setting", entity_id=None,
              metadata={"key": key, "old": old, "new": value})
    await db.commit()
    await db.refresh(row)
    return _entry(spec, row)


OPERATING_PAIR_LOCK_KEY = 7_341_001  # arbitrary constant of the transaction-level advisory lock of the operating pair


async def _check_operating_pair(db: AsyncSession, key: str, value: int) -> None:
    """The operating day must keep start < end. The other half is read from the database, so change them one at a
    time in an order that keeps the pair valid.

    Both rows may not exist yet (defaults), and `FOR UPDATE` cannot lock an absent row, so two first updates could
    each validate against the default of the other and store an invalid pair; with row locks taken in opposite orders
    they could also deadlock. Every writer of either key therefore first takes ONE transaction-level advisory lock
    (PostgreSQL; held until commit or rollback, which also covers the validation) and only then reads the counterpart.
    SQLite (tests) has no concurrent writers to serialise."""
    if db.get_bind().dialect.name == "postgresql":
        await db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": OPERATING_PAIR_LOCK_KEY})
    other_spec = OPERATING_DAY_END_MINUTE if key == OPERATING_DAY_START_MINUTE.key else OPERATING_DAY_START_MINUTE
    other_row = (await db.execute(select(SystemSetting).where(SystemSetting.key == other_spec.key)
                                  .execution_options(populate_existing=True))).scalar_one_or_none()
    other = resolve(other_spec, other_row.value if other_row else None)
    start, end = (value, other) if key == OPERATING_DAY_START_MINUTE.key else (other, value)
    if start >= end:
        raise DomainError("operating_hours_invalid", 422, start_minute=start, end_minute=end)
