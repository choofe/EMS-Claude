"""Chips of a failure episode (redesign-lists): validation of what a FAILURE report sends and writing the rows.

A chip is either a list item (`item_id`) or a short free text («سایر»). At most MAX_TAGS_PER_KIND per kind, the first
is the main one. The list items are locked `FOR SHARE` in id order while the report commits, so an administrator who
deactivates or deletes an item (`FOR UPDATE` on that one row, nothing else) either finishes first (the chip is refused)
or waits (the chip is kept). Lock order position: after the open episode, before `report_sequences`.
"""
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DomainError
from app.core.normalize import clean_text, fold_text
from app.models.episode_lists import MAX_ITEM_NAME_LENGTH, MAX_TAGS_PER_KIND, EpisodeTag, FailureType, RestoreAction

CAUSE, ACTION = "CAUSE", "ACTION"
LIST_MODEL = {CAUSE: FailureType, ACTION: RestoreAction}
_FK = {CAUSE: "failure_type_id", ACTION: "restore_action_id"}


@dataclass(frozen=True)
class Chip:
    item_id: int | None = None
    text: str | None = None

    def audit(self) -> dict:
        return {"item_id": self.item_id} if self.item_id is not None else {"text": self.text}


async def resolve(db: AsyncSession, kind: str, raw: list, *, group_ids: set[int],
                  keep_item_ids: frozenset[int] = frozenset()) -> tuple[Chip, ...]:
    """Validates the submitted chips (objects with `item_id` / `other_text`). A group item is usable only when EVERY group in
    `group_ids` is its group: the group frozen on the episode and the equipment's current group (they differ after a
    management move of stopped equipment, and then only all-groups items qualify; CodeRabbit, PR #36).
    `keep_item_ids` (corrections only): items ALREADY on the episode stay usable although they were deactivated since, so
    correcting one chip never forces a manager to drop another; a NEW item must still be active and in scope."""
    if len(raw) > MAX_TAGS_PER_KIND:
        raise DomainError("too_many_tags", 422, kind=kind, max=MAX_TAGS_PER_KIND)
    chips: list[Chip] = []
    for r in raw:
        if (r.item_id is None) == (r.other_text is None):
            raise DomainError("tag_item_or_text", 422, kind=kind)
        chips.append(Chip(item_id=r.item_id) if r.item_id is not None
                     else Chip(text=clean_text(r.other_text, max_length=MAX_ITEM_NAME_LENGTH, code="invalid_tag_text")))
    seen = [("i", c.item_id) if c.item_id is not None else ("t", fold_text(c.text)) for c in chips]
    if len(set(seen)) != len(seen):
        raise DomainError("tag_duplicate", 422, kind=kind)
    ids = sorted(c.item_id for c in chips if c.item_id is not None)
    if ids:
        model = LIST_MODEL[kind]
        rows = (await db.execute(select(model).where(model.id.in_(ids)).order_by(model.id)
                                 .with_for_update(read=True).execution_options(populate_existing=True))).scalars().all()
        usable = {i.id for i in rows if i.id in keep_item_ids or (i.is_active and (i.group_id is None or group_ids == {i.group_id}))}
        bad = [i for i in ids if i not in usable]
        if bad:
            raise DomainError("tag_item_unavailable", 422, kind=kind, item_ids=bad)
    return tuple(chips)


def save(db: AsyncSession, episode_id: int, kind: str, chips: tuple[Chip, ...]) -> None:
    for position, c in enumerate(chips, start=1):
        db.add(EpisodeTag(episode_id=episode_id, kind=kind, position=position, other_text=c.text,
                          **{_FK[kind]: c.item_id}))


async def read(db: AsyncSession, episode_ids: list[int]) -> dict[tuple[int, str], list[dict]]:
    """Chips of the given episodes by (episode id, kind), first = main. List items carry their CURRENT name (renames
    follow everywhere). Visibility of the episodes is the caller's duty."""
    out: dict[tuple[int, str], list[dict]] = {}
    if not episode_ids:
        return out
    for kind, model in LIST_MODEL.items():
        rows = (await db.execute(select(EpisodeTag.episode_id, getattr(EpisodeTag, _FK[kind]), EpisodeTag.other_text, model.name)
                                 .outerjoin(model, model.id == getattr(EpisodeTag, _FK[kind]))
                                 .where(EpisodeTag.episode_id.in_(episode_ids), EpisodeTag.kind == kind)
                                 .order_by(EpisodeTag.episode_id, EpisodeTag.position))).all()
        for eid, item_id, text, name in rows:
            out.setdefault((eid, kind), []).append({"item_id": item_id, "name": name, "text": text})
    return out
