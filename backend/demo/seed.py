"""Fills an empty, migrated database THROUGH the application services, so every rule of the application holds.

The services date reports from their own clock; `_clock` moves it to the simulated moment for the duration of the run.
Only timestamps written by the database itself (`created_at` of lists, episodes, audit rows) stay «now»."""
import random
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DomainError
from app.core.jalali import to_business_time
from app.core.password_policy import validate_password
from app.core.permissions import Principal
from app.models.parts import Part, Unit
from app.models.report_type import ReportType
from app.schemas.parts import PartLineIn
from app.schemas.reports import ParticipantIn, ReportCreate, TagIn
from app.services import (
    episode_lists, equipment_admin, failure_episodes, group_admin, parts, report_creation, report_followup, user_admin,
)
from app.services.auth_service import PasswordPolicyError
from app.services.runtime_settings import get_auth_policy
from demo import catalog, timeline
from demo.people import Person

# refusals a random monitoring may legitimately meet: it is simply not filed
_SKIPPABLE = {"monitoring_in_stop", "monitoring_confirm_stopped"}


@contextmanager
def _clock():
    class Clock(datetime):
        moment: datetime

        @classmethod
        def now(cls, tz=None):
            return cls.moment.astimezone(tz)

    modules = (report_creation, report_followup)
    for module in modules:
        module.datetime = Clock
    try:
        yield Clock
    finally:
        for module in modules:
            module.datetime = datetime


async def _users(db: AsyncSession, people: list[Person], password: str, group_ids: dict) -> tuple[list, dict]:
    """Returns (account rows for the console, principals by role/group)."""
    managers = [p for p in people if "management" in p.role_ids] or [Person("مدیر نمونه", code=9001, mobile="09120000001")]
    managers.sort(key=lambda p: bool(p.groups))  # `admin` is the manager who belongs to no group
    experts = [p for p in people if "experts" in p.role_ids and p not in managers]
    office = [p for p in people if "administration" in p.role_ids and p not in managers + experts]
    auditors = office[:1] or [Person("بازرس نمونه", code=9002, mobile="09120000002")]
    people = people + [p for p in managers + auditors if p not in people]
    if not experts:
        experts = [p for p in people if p not in managers + auditors][:1]
    codes = [c for c in catalog.GROUPS if c not in catalog.BORROWED_STAFF]
    # groups given by the file are kept as they are; with none at all, the groups are shared out among the experts
    if not any(p.groups for p in experts):
        for i in range(max(len(codes), len(experts))):
            experts[i % len(experts)].groups.append(codes[i % len(codes)])

    accounts, principals = [], {"techs": {c: [] for c in catalog.GROUPS}, "experts": {c: [] for c in catalog.GROUPS}}
    ordered = managers + [p for p in people if p not in managers]  # the manager first: a weak password stops at once
    for person in ordered:
        role, username = "USER", f"u{person.code}"
        if person in managers:
            role, username = "MANAGEMENT", "admin" if person is managers[0] else f"m{person.code}"
        elif person in auditors:
            role, username = "AUDITOR", "auditor"
        elif person in experts:
            role, username = "EXPERT", f"e{person.code}"
        mine = [] if role == "AUDITOR" else list(dict.fromkeys(person.groups))
        mine += [g for g, source in catalog.BORROWED_STAFF.items() if source in mine and g not in mine]
        user = await user_admin.create_user(
            db, username=username, full_name=person.name, role_code=role, password=password,
            must_change_password=False, group_ids=[group_ids[c] for c in mine])
        user.personnel_code, user.mobile, user.is_active = person.code, person.mobile, person.active
        await db.commit()
        principal = Principal(user.id, username, person.name, role, role,
                              frozenset(group_ids[c] for c in mine), False)
        if role == "MANAGEMENT":
            principals.setdefault("manager", principal)
        if person.active and role in ("USER", "EXPERT"):
            for code in mine:
                principals["techs" if role == "USER" else "experts"][code].append(principal)
        accounts.append((username, role, ",".join(mine) or "-", person.name))
    return accounts, principals


async def _lists(db: AsyncSession, manager: Principal, group_ids: dict) -> tuple[dict, list, dict]:
    causes, actions, part_ids = {}, [], {}
    for name in catalog.RESTORE_ACTIONS:
        item = await episode_lists.create_item(db, actor=manager, list_name="restore-actions", name=name, group_id=None)
        actions.append(item["id"])
    units = dict((await db.execute(select(Unit.name, Unit.id))).all())
    for code, group_id in [(None, None), *group_ids.items()]:
        for name, unit in catalog.GENERAL_PARTS if code is None else catalog.GROUP_PARTS[code]:
            await parts.create_part(db, actor=manager, name=name, unit_id=units[unit], group_id=group_id)
        if code:
            causes[code] = [(await episode_lists.create_item(
                db, actor=manager, list_name="failure-types", name=name, group_id=group_id))["id"]
                for name in catalog.FAILURE_TYPES[code]]
    rows = (await db.execute(select(Part.group_id, Part.id, Part.unit_id).order_by(Part.id))).all()
    for code, group_id in group_ids.items():
        part_ids[code] = [(i, u) for g, i, u in rows if g in (None, group_id)]
    return causes, actions, part_ids


def _lines(rng: random.Random, available: list) -> list[PartLineIn]:
    return [PartLineIn(part_id=part, unit_id=unit, quantity=Decimal(rng.randint(1, 4)))
            for part, unit in rng.sample(available, rng.choice((1, 1, 2, 3)))]


async def seed(db: AsyncSession, *, people: list[Person], password: str, days: int, rng: random.Random,
               today: date | None = None) -> dict:
    today = today or to_business_time(datetime.now(timezone.utc)).date()

    # checked before anything is written (the strict rule, as for the manager's own password)
    policy = await get_auth_policy(db)
    if errors := validate_password(password, username="admin", min_length=policy.password_min_length, strict=True):
        raise PasswordPolicyError(errors)
    group_ids = {}
    fixed = random.Random(0)  # the same equipment whatever the seed
    codes = {g: catalog.equipment_codes(g, n, fixed) for g, (_, n, _) in catalog.GROUPS.items()}
    for code, (name, _, _) in catalog.GROUPS.items():
        group_ids[code] = (await group_admin.create_group(db, actor_id=None, code=code, name=name, description=None))["id"]
    accounts, who = await _users(db, people, password, group_ids)
    manager = who["manager"]
    equipment = {}
    for group, items in codes.items():
        for code in items:
            equipment[code] = (await equipment_admin.create_equipment(
                db, actor_id=manager.user_id, equipment_code=code, group_id=group_ids[group], description=None))["id"]
    causes, actions, part_ids = await _lists(db, manager, group_ids)
    types = dict((await db.execute(select(ReportType.kind, ReportType.id).where(ReportType.kind.is_not(None)))).all())

    filed = {kind: 0 for kind in types}
    follow = []  # (report id, group, filed at)
    with _clock() as clock:
        for action in timeline.build(codes, today, days, rng):
            techs, experts = who["techs"][action.group], who["experts"][action.group]
            team = techs or experts or [manager]
            author = rng.choice(experts) if experts and rng.random() < 0.12 else rng.choice(team)
            clock.moment = action.at.astimezone(timezone.utc)
            body = {"report_type_id": types[action.kind], "event_datetime": action.start, "ended_at": action.end,
                    "time_unknown": action.date_only}
            if action.equipment:
                body["equipment_id"] = equipment[action.equipment]
            else:
                body["group_id"] = group_ids[action.group]
            timed_work = action.end is not None or action.date_only
            if timed_work:
                others = [p for p in team if p != author]
                crew = [author, *rng.sample(others, min(len(others), rng.choice((0, 1, 1, 2))))]
                length = int((action.end - action.start) / timedelta(minutes=1)) if action.end else 60
                body["participants"] = [ParticipantIn(user_id=p.user_id, minutes=length if i == 0 else
                                                      rng.randrange(max(15, length // 2), length + 1, 15))
                                        for i, p in enumerate(crew)]
            if action.kind == "FAILURE":
                stop = await failure_episodes.open_episode(db, body["equipment_id"], lock=False)
                opening = action.step in ("INSTANT", "NOTICE", "OPEN")
                closing = action.step in ("INSTANT", "RESTORE")
                body.update(
                    failure_outcome="RESTORED" if closing else "STOPPED",
                    expected_episode_id=stop.id if stop else None,
                    stop_notice_only=action.step == "NOTICE", stop_started_at=action.stop_started,
                    description=rng.choice(catalog.FAILURE_TEXT if opening else
                                           catalog.RESTORE_TEXT if closing else catalog.SESSION_TEXT))
                if opening:
                    body["failure_causes"] = [TagIn(item_id=rng.choices(causes[action.group],
                                              range(len(causes[action.group]), 0, -1))[0])]
                if closing:
                    body["restore_actions"] = [TagIn(item_id=rng.choice(actions))]
                if action.step != "NOTICE" and rng.random() < 0.4:
                    body["part_lines"] = _lines(rng, part_ids[action.group])
            elif action.kind == "MATERIAL_REQUEST":
                body.update(description=rng.choice(catalog.REQUEST_TEXT), part_lines=_lines(rng, part_ids[action.group]))
            else:
                texts = catalog.TOPIC_TEXT if action.kind == "TOPIC" else catalog.MONITORING_TEXT
                body.update(description=rng.choice(texts), needs_followup=action.kind == "TOPIC" and rng.random() < 0.5)
            try:
                result = await report_creation.create_report(db, author, ReportCreate(**body))
            except DomainError as exc:
                if action.kind == "MONITORING" and exc.code in _SKIPPABLE:
                    continue
                raise
            filed[action.kind] += 1
            if result["followup_requested"]:
                follow.append((result["id"], action.group, action.at))
        latest = datetime.now(timezone.utc)
        for report_id, group, at in follow:
            done = at + timedelta(days=rng.randint(1, 8))
            if done < latest and rng.random() < 0.8:
                clock.moment = done.astimezone(timezone.utc)
                await report_followup.set_followup(db, (who["experts"][group] or [manager])[0], report_id, True)
    return {"accounts": accounts, "equipment": len(equipment), **{k.lower(): v for k, v in filed.items()}}
