"""Failure-cause editing (Phase 8, kpi-cause-edit): the one exception to «corrections are MANAGEMENT only».

Who may change the causes of a stop:
  * OPEN stop: whoever may file work on it (`report.create` on the equipment's CURRENT group, equipment active);
  * CLOSED stop: `failure_causes.edit_closed` on the group FROZEN on the stop (its EXPERT, MANAGEMENT).
No reason is asked. The client sends the causes it SAW; if they changed meanwhile the answer is `409
failure_causes_changed`. Every change is audited (`failure_episode.causes`: actor, before, after).

Lock order: equipment (FOR UPDATE) -> episode (FOR UPDATE) -> chip list items (FOR SHARE), the order of a correction.
"""
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DomainError
from app.core.permissions import Capability as C, Principal
from app.core.security import utcnow
from app.models.episode_lists import EpisodeTag
from app.models.equipment import Equipment
from app.models.failure_episode import FailureEpisode
from app.schemas.episodes import CausesChange
from app.services import episode_tags
from app.services.audit import add_audit

Change = tuple[tuple[episode_tags.Chip, ...], tuple[episode_tags.Chip, ...]]  # before, after


def may_edit(principal: Principal, episode: FailureEpisode, equipment: Equipment) -> bool:
    if episode.ended_at is None:
        return equipment.is_active and principal.group_allowed(C.REPORT_CREATE, equipment.group_id)
    return principal.group_allowed(C.FAILURE_CAUSES_EDIT_CLOSED, episode.group_id)


def _scope(episode: FailureEpisode, equipment_group_id: int) -> set[int]:
    """The groups a NEW list item must belong to. An open stop on moved equipment has two, so it takes all-groups items
    only (as at creation); a closed one is its own group's history."""
    return {episode.group_id} | ({equipment_group_id} if episode.ended_at is None else set())


def option_group(episode: FailureEpisode, equipment_group_id: int) -> int | None:
    """For the pickers: the one group whose own items may be newly chosen; None = all-groups items only."""
    scope = _scope(episode, equipment_group_id)
    return next(iter(scope)) if len(scope) == 1 else None


async def plan_change(db: AsyncSession, episode: FailureEpisode, raw: list, expected: list, *,
                      equipment_group_id: int) -> Change | None:
    """Validates the new causes against the ones on the stop; None = the same causes. The caller holds both locks and
    has checked permission."""
    rows = (await episode_tags.read(db, [episode.id])).get((episode.id, episode_tags.CAUSE), [])
    before = tuple(episode_tags.Chip(item_id=r["item_id"]) if r["item_id"] is not None
                   else episode_tags.Chip(text=r["text"]) for r in rows)
    if before != tuple(episode_tags.Chip(item_id=t.item_id, text=t.other_text) for t in expected):
        raise DomainError("failure_causes_changed", 409)
    if not raw:
        raise DomainError("failure_cause_required", 422)
    after = await episode_tags.resolve(db, episode_tags.CAUSE, raw, group_ids=_scope(episode, equipment_group_id),
                                       keep_item_ids=frozenset(c.item_id for c in before if c.item_id is not None))
    return None if after == before else (before, after)


async def write_change(db: AsyncSession, episode: FailureEpisode, change: Change, *, actor_id: int,
                       report_id: int | None = None) -> None:
    before, after = change
    episode.updated_at = utcnow()  # a stale correction form must see the change
    # delete first (executed now): the unit of work would insert before it deletes and hit the unique slot
    await db.execute(delete(EpisodeTag).where(EpisodeTag.episode_id == episode.id, EpisodeTag.kind == episode_tags.CAUSE))
    episode_tags.save(db, episode.id, episode_tags.CAUSE, after)
    await db.flush()
    add_audit(db, actor_id=actor_id, action="failure_episode.causes", entity_type="failure_episode", entity_id=episode.id,
              metadata={"equipment_id": episode.equipment_id, "report_id": report_id,
                        "before": [c.audit() for c in before], "after": [c.audit() for c in after]})


async def change_causes(db: AsyncSession, principal: Principal, episode_id: int, body: CausesChange) -> dict:
    # The equipment id of an episode never changes, so reading it unlocked is safe.
    equipment_id = (await db.execute(select(FailureEpisode.equipment_id).where(FailureEpisode.id == episode_id))).scalar_one_or_none()
    if equipment_id is None:
        raise DomainError("episode_not_found", 404)
    equipment = (await db.execute(select(Equipment).where(Equipment.id == equipment_id).with_for_update()
                                  .execution_options(populate_existing=True))).scalar_one()
    episode = (await db.execute(select(FailureEpisode).where(FailureEpisode.id == episode_id).with_for_update()
                                .execution_options(populate_existing=True))).scalar_one()
    if not may_edit(principal, episode, equipment):
        if principal.group_allowed(C.REPORT_VIEW, episode.group_id):
            raise DomainError("forbidden", 403)
        raise DomainError("episode_not_found", 404)  # same answer for missing and not-yours
    change = await plan_change(db, episode, body.causes, body.expected_causes, equipment_group_id=equipment.group_id)
    if change is None:
        raise DomainError("no_change", 422)
    await write_change(db, episode, change, actor_id=principal.user_id)
    causes = (await episode_tags.read(db, [episode.id]))[(episode.id, episode_tags.CAUSE)]  # before the locks go
    await db.commit()
    return {"causes": causes}
