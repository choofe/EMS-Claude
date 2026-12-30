"""Management of the failure-type and restore-action lists (redesign-lists). One implementation for both lists.

Rules: names are compared on a folded key (spaces, ZWNJ, Arabic yeh/kaf and case do not make a different name;
deactivated items count too). A group's item may not repeat a name of its group or of an all-groups item (a form shows
both together); an all-groups item may not repeat any name; two groups may each use one name. A rename changes the one row, so every chip and statistic follows it; the audit row
keeps the old and the new name and how many chips already use the item, because a rename also changes what old reports
mean (a meaning change should be a NEW item plus deactivating the old one — the administrator's judgement). `group_id`
is fixed at creation. An item that a chip references cannot be deleted, only deactivated; one that no chip references can be
deleted (also one whose last chip a correction replaced: the audit rows keep its name). Writing: see WRITE_CAPABILITY; a GROUPS-scoped writer (EXPERT, failure types) may touch only the items of
his own groups, never an all-groups item. Writers lock only the item row (`FOR UPDATE`), the report creation locks the items it uses `FOR SHARE`.
"""
from sqlalchemy import delete, func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DomainError
from app.core.normalize import clean_text, fold_text
from app.core.permissions import Capability, Principal, Scope
from app.models.episode_lists import MAX_ITEM_NAME_LENGTH, EpisodeTag, FailureType, RestoreAction
from app.models.group import Group
from app.services.audit import add_audit

LISTS = {  # URL segment -> (model, audit/entity name, EpisodeTag column)
    "failure-types": (FailureType, "failure_type", EpisodeTag.failure_type_id),
    "restore-actions": (RestoreAction, "restore_action", EpisodeTag.restore_action_id),
}


WRITE_CAPABILITY = {"failure-types": Capability.FAILURE_TYPES_EDIT, "restore-actions": Capability.REPORT_TYPES_MANAGE}


def _require_writable(principal: Principal, list_name: str, group_id: int | None) -> None:
    """403 unless the caller may write an item of this group (None = all groups)."""
    scope = principal.scope(WRITE_CAPABILITY[list_name])
    if scope is Scope.ALL or (scope is Scope.GROUPS and group_id in principal.group_ids):
        return
    raise DomainError("forbidden", 403)


def _view(item, usage: int | None) -> dict:
    return {"id": item.id, "group_id": item.group_id, "name": item.name, "is_active": item.is_active,
            "usage_count": usage, "created_at": item.created_at, "updated_at": item.updated_at}


async def _usage(db: AsyncSession, column, item_id: int) -> int:
    return (await db.execute(select(func.count()).select_from(EpisodeTag).where(column == item_id))).scalar_one()


async def list_items(db: AsyncSession, principal: Principal, list_name: str, *, group_id: int | None,
                     include_inactive: bool) -> list[dict]:
    """Items the caller may see: everybody sees the all-groups items; group items only for his groups (MANAGEMENT and
    AUDITOR: all). `group_id` narrows to what is usable in that group. Inactive items and usage counts: only for the items
    the caller may write."""
    model, _, column = LISTS[list_name]
    scope = principal.scope(WRITE_CAPABILITY[list_name])
    own = sorted(principal.group_ids)
    stmt = select(model).order_by(model.name, model.id)
    if not (include_inactive and scope is Scope.ALL):
        active = model.is_active.is_(True)
        stmt = stmt.where(or_(active, model.group_id.in_(own)) if include_inactive and scope is Scope.GROUPS else active)
    if group_id is not None:
        stmt = stmt.where(or_(model.group_id.is_(None), model.group_id == group_id))
    if principal.scope(Capability.GROUPS_VIEW) is not Scope.ALL:
        stmt = stmt.where(or_(model.group_id.is_(None), model.group_id.in_(sorted(principal.group_ids))))
    items = (await db.execute(stmt)).scalars().all()
    writable = lambda i: scope is Scope.ALL or (scope is Scope.GROUPS and i.group_id in principal.group_ids)  # noqa: E731
    return [_view(i, await _usage(db, column, i.id) if writable(i) else None) for i in items]


async def _name_taken(db: AsyncSession, model, key: str, group_id: int | None, *, except_id: int | None = None) -> bool:
    """Is the name in use where an item of `group_id` would be shown? On PostgreSQL the key is locked until commit:
    the indexes cannot see a clash between an all-groups item and a group item created at the same moment."""
    if db.get_bind().dialect.name == "postgresql":
        await db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
                         {"k": f"ems:list:{model.__tablename__}:{key}"})
    stmt = select(model.id).where(model.name_key == key)
    if group_id is not None:
        stmt = stmt.where(or_(model.group_id.is_(None), model.group_id == group_id))
    if except_id is not None:
        stmt = stmt.where(model.id != except_id)
    return (await db.execute(stmt.limit(1))).first() is not None


async def create_item(db: AsyncSession, *, actor: Principal, list_name: str, name: str, group_id: int | None) -> dict:
    model, entity, _ = LISTS[list_name]
    _require_writable(actor, list_name, group_id)  # before any lookup, so a refusal tells nothing about other groups
    name = clean_text(name, max_length=MAX_ITEM_NAME_LENGTH, code="invalid_name")
    key = fold_text(name)
    if group_id is not None and (await db.execute(select(Group.id).where(Group.id == group_id))).first() is None:
        raise DomainError("group_not_found", 404)
    if await _name_taken(db, model, key, group_id):
        raise DomainError("list_item_name_taken", 409)
    item = model(name=name, name_key=key, group_id=group_id)
    db.add(item)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise DomainError("list_item_name_taken", 409) from None
    add_audit(db, actor_id=actor.user_id, action=f"{entity}.create", entity_type=entity, entity_id=item.id,
              metadata={"name": name, "group_id": group_id})
    await db.commit()
    await db.refresh(item)
    return _view(item, 0)


async def _locked(db: AsyncSession, actor: Principal, list_name: str, item_id: int):
    """The item, locked, if the caller may write it: another group's item does not exist for him (404). The scope is
    checked BEFORE the lock (`group_id` never changes), so a refused request never makes a report wait."""
    model = LISTS[list_name][0]
    row = (await db.execute(select(model.group_id).where(model.id == item_id))).first()
    if row is None or (actor.scope(WRITE_CAPABILITY[list_name]) is not Scope.ALL and row.group_id is not None
                       and row.group_id not in actor.group_ids):
        raise DomainError("list_item_not_found", 404)
    _require_writable(actor, list_name, row.group_id)
    item = (await db.execute(select(model).where(model.id == item_id).with_for_update()
                             .execution_options(populate_existing=True))).scalar_one_or_none()
    if item is None:  # deleted between the two reads
        raise DomainError("list_item_not_found", 404)
    return item


async def rename_item(db: AsyncSession, *, actor: Principal, list_name: str, item_id: int, name: str) -> dict:
    model, entity, column = LISTS[list_name]
    item = await _locked(db, actor, list_name, item_id)
    new = clean_text(name, max_length=MAX_ITEM_NAME_LENGTH, code="invalid_name")
    usage = await _usage(db, column, item.id)
    if new != item.name:
        key = fold_text(new)
        if await _name_taken(db, model, key, item.group_id, except_id=item.id):
            await db.rollback()
            raise DomainError("list_item_name_taken", 409)
        add_audit(db, actor_id=actor.user_id, action=f"{entity}.rename", entity_type=entity, entity_id=item.id,
                  metadata={"old_name": item.name, "new_name": new, "usage_count": usage})
        item.name, item.name_key = new, key
        try:
            await db.flush()
        except IntegrityError:
            await db.rollback()
            raise DomainError("list_item_name_taken", 409) from None
    await db.commit()
    await db.refresh(item)
    return _view(item, usage)


async def set_item_active(db: AsyncSession, *, actor: Principal, list_name: str, item_id: int, active: bool) -> dict:
    model, entity, column = LISTS[list_name]
    item = await _locked(db, actor, list_name, item_id)
    if item.is_active != active:
        item.is_active = active
        add_audit(db, actor_id=actor.user_id, action=f"{entity}.{'activate' if active else 'deactivate'}",
                  entity_type=entity, entity_id=item.id, metadata={"name": item.name})
    await db.commit()
    await db.refresh(item)
    return _view(item, await _usage(db, column, item.id))


async def delete_item(db: AsyncSession, *, actor: Principal, list_name: str, item_id: int) -> None:
    model, entity, column = LISTS[list_name]
    item = await _locked(db, actor, list_name, item_id)
    if await _usage(db, column, item.id):
        await db.rollback()
        raise DomainError("list_item_in_use", 409)
    add_audit(db, actor_id=actor.user_id, action=f"{entity}.delete", entity_type=entity, entity_id=item.id,
              metadata={"name": item.name, "group_id": item.group_id})
    await db.execute(delete(model).where(model.id == item.id))
    await db.commit()
