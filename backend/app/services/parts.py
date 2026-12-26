# path: backend/app/services/parts.py
"""Management of units and consumable parts (redesign-parts-lists, decided 2026-12-25).

Units: MANAGEMENT only. Parts: MANAGEMENT everything; EXPERT (`parts.edit`, GROUPS) everything on the parts of his own
groups, and on the general list he may only ADD. Another group's part does not exist for him (404).
Reading: general parts for everyone, group parts for members (MANAGEMENT and AUDITOR: all); inactive ones only for who
may write them. `similar` deliberately shows every group's names to anyone who may add parts, to stop near-duplicates.

Merge into general (MANAGEMENT): adding a general part whose name group parts already have moves their report lines to it
and deletes them, in one transaction, only when `merge_part_ids` equals exactly the parts that exist now (the preview).
Lines keep their own unit. Irreversible.

Locks: a part write takes its unit `FOR SHARE`, a unit write takes the unit `FOR UPDATE` (so «referenced?» cannot change
under it); a part write on an existing row takes the part `FOR UPDATE`; names are serialised by an advisory lock.
A merge locks the group parts BEFORE the unit and the name, the same order as an update.
"""
from difflib import SequenceMatcher

from sqlalchemy import delete, func, or_, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DomainError
from app.core.normalize import clean_text, fold_text
from app.core.permissions import Capability, Principal, Scope
from app.models.group import Group
from app.models.parts import MAX_PART_NAME_LENGTH, MAX_UNIT_NAME_LENGTH, Part, ReportPart, Unit
from app.services.audit import add_audit

SIMILAR_LIMIT = 10
SIMILAR_RATIO = 0.7


async def _lock_name(db: AsyncSession, key: str) -> None:
    """PostgreSQL only: the two partial indexes cannot see a general and a group part created at the same moment."""
    if db.get_bind().dialect.name == "postgresql":
        await db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"ems:list:parts:{key}"})


async def _flush_named(db: AsyncSession, code: str) -> None:
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise DomainError(code, 409) from None


def _audit(db: AsyncSession, actor: Principal, entity: str, verb: str, entity_id: int, metadata: dict) -> None:
    add_audit(db, actor_id=actor.user_id, action=f"{entity}.{verb}", entity_type=entity, entity_id=entity_id,
              metadata=metadata)


# ---------------------------------------------------------------- units
def _unit_view(unit: Unit, usage: int | None) -> dict:
    return {"id": unit.id, "name": unit.name, "is_active": unit.is_active, "usage_count": usage}


async def _unit_usage(db: AsyncSession, unit_id: int) -> int:
    """Parts and report lines that reference the unit."""
    total = 0
    for model in (Part, ReportPart):
        total += (await db.execute(select(func.count()).select_from(model).where(model.unit_id == unit_id))).scalar_one()
    return total


async def _line_counts(db: AsyncSession, part_ids: list[int]) -> dict[int, int]:
    stmt = (select(ReportPart.part_id, func.count()).where(ReportPart.part_id.in_(part_ids))
            .group_by(ReportPart.part_id))
    return dict((await db.execute(stmt)).all())


async def list_units(db: AsyncSession, principal: Principal, *, include_inactive: bool) -> list[dict]:
    manager = principal.scope(Capability.REPORT_TYPES_MANAGE) is Scope.ALL
    stmt = select(Unit).order_by(Unit.name, Unit.id)
    if not (include_inactive and manager):
        stmt = stmt.where(Unit.is_active.is_(True))
    units = (await db.execute(stmt)).scalars().all()
    return [_unit_view(u, await _unit_usage(db, u.id) if manager else None) for u in units]


async def _locked_unit(db: AsyncSession, unit_id: int, *, shared: bool = False) -> Unit:
    unit = (await db.execute(select(Unit).where(Unit.id == unit_id).with_for_update(read=shared)
                             .execution_options(populate_existing=True))).scalar_one_or_none()
    if unit is None:
        raise DomainError("unit_not_found", 404)
    return unit


async def _unit_name(db: AsyncSession, raw: str, *, except_id: int | None = None) -> tuple[str, str]:
    name = clean_text(raw, max_length=MAX_UNIT_NAME_LENGTH, code="invalid_name")
    key = fold_text(name)
    stmt = select(Unit.id).where(Unit.name_key == key)
    if except_id is not None:
        stmt = stmt.where(Unit.id != except_id)
    if (await db.execute(stmt)).first() is not None:
        raise DomainError("unit_name_taken", 409)
    return name, key


async def create_unit(db: AsyncSession, *, actor: Principal, name: str) -> dict:
    name, key = await _unit_name(db, name)
    unit = Unit(name=name, name_key=key)
    db.add(unit)
    await _flush_named(db, "unit_name_taken")
    _audit(db, actor, "unit", "create", unit.id, {"name": name})
    view = _unit_view(unit, 0)
    await db.commit()
    return view


async def rename_unit(db: AsyncSession, *, actor: Principal, unit_id: int, name: str) -> dict:
    unit = await _locked_unit(db, unit_id)
    usage = await _unit_usage(db, unit.id)
    new, key = await _unit_name(db, name, except_id=unit.id)
    if new != unit.name:
        if usage:
            raise DomainError("unit_in_use", 409)
        _audit(db, actor, "unit", "rename", unit.id, {"old_name": unit.name, "new_name": new})
        unit.name, unit.name_key = new, key
        await _flush_named(db, "unit_name_taken")
    view = _unit_view(unit, usage)
    await db.commit()
    return view


async def set_unit_active(db: AsyncSession, *, actor: Principal, unit_id: int, active: bool) -> dict:
    unit = await _locked_unit(db, unit_id)
    if unit.is_active != active:
        unit.is_active = active
        _audit(db, actor, "unit", "activate" if active else "deactivate", unit.id, {"name": unit.name})
    view = _unit_view(unit, await _unit_usage(db, unit.id))
    await db.commit()
    return view


async def delete_unit(db: AsyncSession, *, actor: Principal, unit_id: int) -> None:
    unit = await _locked_unit(db, unit_id)
    if await _unit_usage(db, unit.id):
        raise DomainError("unit_in_use", 409)
    _audit(db, actor, "unit", "delete", unit.id, {"name": unit.name})
    await db.execute(delete(Unit).where(Unit.id == unit.id))
    await db.commit()


# ---------------------------------------------------------------- parts
def _part_select():
    return (select(Part, Unit.name, Group.code).join(Unit, Unit.id == Part.unit_id)
            .outerjoin(Group, Group.id == Part.group_id))


def _part_view(part: Part, unit_name: str, group_code: str | None) -> dict:
    return {"id": part.id, "group_id": part.group_id, "group_code": group_code, "name": part.name,
            "unit_id": part.unit_id, "unit_name": unit_name, "is_active": part.is_active, "updated_at": part.updated_at}


async def _commit_and_view(db: AsyncSession, part_id: int) -> dict:
    """The answer is read while this transaction still holds the row, and returned only if the commit succeeds."""
    await db.flush()
    row = (await db.execute(_part_select().where(Part.id == part_id).execution_options(populate_existing=True))).one()
    view = _part_view(*row)
    await db.commit()
    return view


async def list_parts(db: AsyncSession, principal: Principal, *, group_id: int | None, source: str,
                     q: str | None, include_inactive: bool) -> list[dict]:
    """`group_id` narrows to what a report of that group may use; `source` picks its own parts, the general ones or both."""
    scope = principal.scope(Capability.PARTS_EDIT)
    own = sorted(principal.group_ids)
    stmt = _part_select().order_by(Part.name, Part.id)
    if principal.scope(Capability.GROUPS_VIEW) is not Scope.ALL:
        stmt = stmt.where(or_(Part.group_id.is_(None), Part.group_id.in_(own)))
    if not (include_inactive and scope is Scope.ALL):
        active = Part.is_active.is_(True)
        stmt = stmt.where(or_(active, Part.group_id.in_(own)) if include_inactive and scope is Scope.GROUPS else active)
    if group_id is not None:
        stmt = stmt.where(or_(Part.group_id.is_(None), Part.group_id == group_id))
    if source == "general":
        stmt = stmt.where(Part.group_id.is_(None))
    elif source == "group":
        stmt = stmt.where(Part.group_id.is_not(None))
    if q and (key := fold_text(q)):
        stmt = stmt.where(Part.name_key.contains(key, autoescape=True))
    return [_part_view(*row) for row in (await db.execute(stmt)).all()]


async def similar_parts(db: AsyncSession, name: str) -> list[dict]:
    """Names close to `name` in the general list and in EVERY group, inactive ones included; closest first."""
    key = fold_text(name)
    if len(key) < 2:
        return []
    scored = []
    for part_id, other in (await db.execute(select(Part.id, Part.name_key))).all():
        ratio = SequenceMatcher(None, key, other).ratio()
        if key in other or (len(other) >= 2 and other in key) or ratio >= SIMILAR_RATIO:
            scored.append((-ratio, part_id))
    ids = [part_id for _, part_id in sorted(scored)[:SIMILAR_LIMIT]]
    rows = (await db.execute(_part_select().where(Part.id.in_(ids)))).all()
    return sorted((_part_view(*row) for row in rows), key=lambda v: ids.index(v["id"]))


def _clean_part_name(raw: str) -> tuple[str, str]:
    name = clean_text(raw, max_length=MAX_PART_NAME_LENGTH, code="invalid_name")
    return name, fold_text(name)


async def _part_name(db: AsyncSession, raw: str, group_id: int | None, *, except_id: int | None = None) -> tuple[str, str]:
    name, key = _clean_part_name(raw)
    await _lock_name(db, key)
    stmt = select(Part.id).where(Part.name_key == key)
    if group_id is not None:
        stmt = stmt.where(or_(Part.group_id.is_(None), Part.group_id == group_id))
    if except_id is not None:
        stmt = stmt.where(Part.id != except_id)
    if (await db.execute(stmt.limit(1))).first() is not None:
        raise DomainError("part_name_taken", 409)
    return name, key


async def _usable_unit(db: AsyncSession, unit_id: int) -> Unit:
    unit = await _locked_unit(db, unit_id, shared=True)
    if not unit.is_active:
        raise DomainError("unit_inactive", 422)
    return unit


def _group_parts_named(key: str):
    return select(Part.id).where(Part.group_id.is_not(None), Part.name_key == key).order_by(Part.id)


async def _general_name_free(db: AsyncSession, key: str) -> None:
    if (await db.execute(select(Part.id).where(Part.group_id.is_(None), Part.name_key == key))).first() is not None:
        raise DomainError("part_name_taken", 409)


async def merge_preview(db: AsyncSession, actor: Principal, name: str) -> list[dict]:
    """The group parts a new general part of this name would absorb, with the report lines that would move."""
    if actor.scope(Capability.PARTS_EDIT) is not Scope.ALL:
        raise DomainError("forbidden", 403)
    _, key = _clean_part_name(name)
    await _general_name_free(db, key)
    rows = (await db.execute(_part_select().where(Part.id.in_(_group_parts_named(key))).order_by(Group.code))).all()
    counts = await _line_counts(db, [row[0].id for row in rows])
    return [{**_part_view(*row), "usage_count": counts.get(row[0].id, 0)} for row in rows]


async def _merge_into(db: AsyncSession, actor: Principal, general: Part, part_ids: list[int]) -> None:
    """Callers hold the group parts FOR UPDATE, so no new line can reach them."""
    counts = await _line_counts(db, part_ids)
    old = (await db.execute(select(Part.id, Part.group_id, Part.unit_id, Part.name).where(Part.id.in_(part_ids))
                            .order_by(Part.id))).all()
    await db.execute(update(ReportPart).where(ReportPart.part_id.in_(part_ids)).values(part_id=general.id))
    await db.execute(delete(Part).where(Part.id.in_(part_ids)))
    _audit(db, actor, "part", "merge", general.id, {"name": general.name, "merged": [
        {"part_id": p.id, "group_id": p.group_id, "unit_id": p.unit_id, "name": p.name, "lines": counts.get(p.id, 0)}
        for p in old]})


async def create_part(db: AsyncSession, *, actor: Principal, name: str, unit_id: int, group_id: int | None,
                      merge_part_ids: list[int] | None = None) -> dict:
    # Before any lookup, so a refusal tells nothing about other groups. The general list is open to every part editor.
    if actor.scope(Capability.PARTS_EDIT) is not Scope.ALL and group_id is not None and group_id not in actor.group_ids:
        raise DomainError("forbidden", 403)
    if group_id is not None and (await db.execute(select(Group.id).where(Group.id == group_id))).first() is None:
        raise DomainError("group_not_found", 404)
    manager_general = group_id is None and actor.scope(Capability.PARTS_EDIT) is Scope.ALL
    if merge_part_ids is not None and not manager_general:
        raise DomainError("forbidden", 403)
    found: list[int] = []
    locked: list[int] = []
    if manager_general:  # lock order: the parts to absorb, then the unit, then the name
        name, key = _clean_part_name(name)
        locked = list((await db.execute(_group_parts_named(key).with_for_update())).scalars())
        await _usable_unit(db, unit_id)
        await _lock_name(db, key)
        await _general_name_free(db, key)
        found = list((await db.execute(_group_parts_named(key))).scalars())  # read again under the name lock
        if found and merge_part_ids is None:
            raise DomainError("part_merge_required", 409)
        # Only locked parts may be absorbed: one renamed away and back in between would be moved and counted unlocked.
        if set(found) != set(merge_part_ids or []) or not set(found) <= set(locked):
            raise DomainError("part_merge_stale", 409)
    else:
        await _usable_unit(db, unit_id)
        name, key = await _part_name(db, name, group_id)
    part = Part(name=name, name_key=key, unit_id=unit_id, group_id=group_id)
    db.add(part)
    await _flush_named(db, "part_name_taken")
    _audit(db, actor, "part", "create", part.id, {"name": name, "group_id": group_id, "unit_id": unit_id})
    if found:
        await _merge_into(db, actor, part, found)
    return await _commit_and_view(db, part.id)


async def _locked_part(db: AsyncSession, actor: Principal, part_id: int) -> Part:
    """The part, locked, if the caller may change it. Scope is checked BEFORE the lock (`group_id` never changes)."""
    everything = actor.scope(Capability.PARTS_EDIT) is Scope.ALL
    row = (await db.execute(select(Part.group_id).where(Part.id == part_id))).first()
    if row is None or (not everything and row.group_id is not None and row.group_id not in actor.group_ids):
        raise DomainError("part_not_found", 404)
    if not everything and row.group_id is None:
        raise DomainError("forbidden", 403)
    part = (await db.execute(select(Part).where(Part.id == part_id).with_for_update()
                             .execution_options(populate_existing=True))).scalar_one_or_none()
    if part is None:  # deleted between the two reads
        raise DomainError("part_not_found", 404)
    return part


async def update_part(db: AsyncSession, *, actor: Principal, part_id: int, name: str | None, unit_id: int | None) -> dict:
    part = await _locked_part(db, actor, part_id)
    changes: dict = {}
    if unit_id is not None and unit_id != part.unit_id:
        await _usable_unit(db, unit_id)
        changes["unit_id"] = [part.unit_id, unit_id]
        part.unit_id = unit_id
    if name is not None:
        new, key = await _part_name(db, name, part.group_id, except_id=part.id)
        if new != part.name:
            changes["name"] = [part.name, new]
            part.name, part.name_key = new, key
    if changes:
        await _flush_named(db, "part_name_taken")
        _audit(db, actor, "part", "update", part.id, changes)
    return await _commit_and_view(db, part_id)


async def set_part_active(db: AsyncSession, *, actor: Principal, part_id: int, active: bool) -> dict:
    part = await _locked_part(db, actor, part_id)
    if part.is_active != active:
        part.is_active = active
        _audit(db, actor, "part", "activate" if active else "deactivate", part.id, {"name": part.name})
    return await _commit_and_view(db, part_id)


async def delete_part(db: AsyncSession, *, actor: Principal, part_id: int) -> None:
    part = await _locked_part(db, actor, part_id)
    if await _line_counts(db, [part.id]):  # soft-deleted reports too: their lines still reference the part
        raise DomainError("part_in_use", 409)
    _audit(db, actor, "part", "delete", part.id, {"name": part.name, "group_id": part.group_id})
    await db.execute(delete(Part).where(Part.id == part.id))
    await db.commit()
