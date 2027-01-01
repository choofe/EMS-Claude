"""
Report creation (Phase 6; spec s.14-17, Phase 0 decisions #4/#6, 2026-09-27 snapshot rule).

ONE transaction does everything, in a fixed lock order so concurrent creators can never deadlock:
  equipment row (FOR SHARE; FOR UPDATE for built-in FAILURE reports) -> report-type row (FOR SHARE) -> [attached request's type row FOR SHARE] -> [group row FOR SHARE, general reports] -> [draft row FOR UPDATE] -> [open episode FOR UPDATE, then the list items of its chips FOR SHARE in id order; FAILURE reports] -> report_sequences row
  (the UPDATE ... RETURNING; part lines lock their parts and units just before it, see `report_parts`) -> inserts -> audit -> commit.
The sequence row is taken last and held only until commit, so numbers are unique and gap-free: a failed
creation rolls the counter back with everything else.

Everything is re-validated here whatever the client (or a draft) says:
  * equipment must be in the caller's REPORT_CREATE scope and active (not-yours == missing -> 404); it may be
    omitted only for types whose equipment_mode is not REQUIRED (NONE rejects equipment altogether), then an explicit in-scope
    group is required;
  * labor rules follow the type's labor_mode (REQUIRED >=1 / OPTIONAL any / NONE none);
  * reports.group_id is a snapshot of equipment.group_id taken now; the FOR SHARE lock stops a concurrent
    equipment move from changing it between our read and our insert;
  * participants: active users only, each at most once, and eligible per `participant_filter` (the single
    place that rule lives — the candidate-list endpoint uses it too, so the UI list and the server check
    cannot drift apart).
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import DomainError
from app.core.jalali import jalali_year, report_year_prefix
from app.core.permissions import Capability, Principal, Scope
from app.core.scoping import apply_equipment_scope, apply_group_scope
from app.models.equipment import Equipment
from app.models.favorite_person import FavoritePerson, UserReportPreference
from app.models.group import Group
from app.models.parts import ReportPart
from app.models.report import Report
from app.models.report_draft import ReportDraft
from app.models.report_participant import ReportParticipant
from app.models.report_sequence import ReportSequence
from app.models.report_type import ReportType
from app.models.user import User
from app.models.user_group import UserGroup
from app.models.report_participant import MAX_PARTICIPANT_MINUTES
from app.schemas.reports import MAX_DESCRIPTION_LENGTH, MAX_PARTICIPANTS, ReportCreate
from app.services import episode_causes, episode_tags, failure_episodes, report_attached, report_parts, report_links
from app.services.audit import add_audit
from app.services.report_timing import resolve_timing
from app.services import monitoring_stops
from app.services.queries import LIKE_ESCAPE, contains_pattern
from app.services.runtime_settings import (
    ReportEntryPolicy, get_failure_advisory_minutes, get_favorite_people_max, get_report_entry_policy,
)

FUTURE_TOLERANCE = timedelta(minutes=5)  # approved 2026-10-16: clock skew between phone and server

# Phase 6c quick-add (approved 2026-10-31; fixed in code on purpose, not settings).
FREQUENT_WINDOW = timedelta(days=30)  # a colleague counts only through the author's own reports of the last 30 days
FREQUENT_MIN_REPORTS = 2              # ... and only when he/she appears in at least 2 of them
FREQUENT_POOL = 15                    # candidates returned, best first; the form shows 5 at a time and refills as people are picked
# After the frequent people, the people of the author's latest own report (any age) fill the pool: someone who files
# rarely (every few months) has nobody frequent in 30 days but still benefits from the people of the last report.


def _unrestricted(principal: Principal, policy: ReportEntryPolicy) -> bool:
    """True when `principal` may list ANY active user as a participant, whatever the report's group."""
    return (
        principal.scope(Capability.REPORT_CREATE) is Scope.ALL
        or (principal.role_code == "EXPERT" and policy.expert_participants_all_users)
        or (principal.role_code == "USER" and policy.user_participants_all_users)
    )


def participant_filter(principal: Principal, policy: ReportEntryPolicy, group_id: int):
    """WHERE-clause of users that `principal` may list as participants of a report in `group_id`."""
    active = User.is_active.is_(True)
    if _unrestricted(principal, policy):
        return active
    members = select(UserGroup.user_id).where(UserGroup.group_id == group_id)
    return and_(active, User.id.in_(members))


def participant_filter_any_group(principal: Principal, policy: ReportEntryPolicy):
    """Users `principal` could list as participants in AT LEAST ONE group he may file in (Phase 6d: the check made when
    a person is starred; the report's own group is re-checked with `participant_filter` whenever the star is used).
    Shares `_unrestricted` with `participant_filter`, so the two rules cannot drift apart."""
    active = User.is_active.is_(True)
    if _unrestricted(principal, policy):
        return active
    members = select(UserGroup.user_id).where(UserGroup.group_id.in_(sorted(principal.group_ids)))
    return and_(active, User.id.in_(members))


async def _equipment_for_report(db: AsyncSession, principal: Principal, equipment_id: int, *, lock: bool, exclusive: bool = False):
    # Lock/read the equipment row ALONE, then load its group in a second query. A joined
    # `SELECT ... FOR SHARE OF equipment` is wrong under a concurrent equipment move: Postgres re-checks the
    # join against the group row it read before the move, the join no longer matches, and the row silently
    # disappears (spurious 404). Found by test_equipment_move_during_creation_never_mixes_group_and_number.
    stmt = apply_equipment_scope(select(Equipment).where(Equipment.id == equipment_id), principal,
                                 Capability.REPORT_CREATE)
    if lock:
        # FAILURE reports lock exclusively: they serialise per equipment, so the open-episode state cannot change under them.
        stmt = stmt.with_for_update(read=not exclusive).execution_options(populate_existing=True)
    equipment = (await db.execute(stmt)).scalar_one_or_none()
    if equipment is None:
        raise DomainError("equipment_not_found", 404)  # same answer for "missing" and "not yours"
    if not equipment.is_active:
        raise DomainError("equipment_inactive", 409)
    group = (await db.execute(select(Group).where(Group.id == equipment.group_id))).scalar_one()
    return equipment, group


async def _group_for_report(db: AsyncSession, principal: Principal, group_id: int | None, *, lock: bool) -> Group:
    """Group chosen explicitly (general reports). Outside the caller's REPORT_CREATE scope == missing -> 404."""
    if group_id is None:
        raise DomainError("group_required", 422)
    stmt = apply_group_scope(select(Group).where(Group.id == group_id), principal, Capability.REPORT_CREATE)
    if lock:  # deactivating a group takes FOR UPDATE on it: we either finish first or see it inactive
        stmt = stmt.with_for_update(read=True).execution_options(populate_existing=True)
    group = (await db.execute(stmt)).scalar_one_or_none()
    if group is None:
        raise DomainError("group_not_found", 404)
    if not group.is_active:
        raise DomainError("group_inactive", 409)
    return group


async def participant_candidates(db: AsyncSession, principal: Principal, equipment_id: int | None,
                                 group_id: int | None, q: str | None, limit: int, favorites_only: bool = False) -> list[dict]:
    if (equipment_id is None) == (group_id is None):
        raise DomainError("equipment_or_group_required", 422)
    if equipment_id is not None:
        _, group = await _equipment_for_report(db, principal, equipment_id, lock=False)
    else:
        group = await _group_for_report(db, principal, group_id, lock=False)
    policy = await get_report_entry_policy(db)
    # Phase 6d: `is_favorite` is about the CALLER's own private shortlist; the eligibility filter is applied first and
    # always, so a star can never add anybody to the list.
    is_favorite = User.id.in_(select(FavoritePerson.favorite_user_id).where(FavoritePerson.owner_id == principal.user_id))
    stmt = select(User.id, User.full_name, is_favorite.label("is_favorite")).where(participant_filter(principal, policy, group.id))
    if favorites_only:
        stmt = stmt.where(is_favorite)
    if q and q.strip():
        stmt = stmt.where(User.full_name.ilike(contains_pattern(q), escape=LIKE_ESCAPE))
    rows = (await db.execute(stmt.order_by(User.full_name, User.id).limit(limit))).all()
    return [{"id": i, "full_name": n, "is_favorite": bool(f)} for i, n, f in rows]


async def participant_suggestions(db: AsyncSession, principal: Principal, equipment_id: int | None,
                                  group_id: int | None) -> dict:
    """Quick-add people (Phase 6c), ranked best first:
      1. colleagues in at least FREQUENT_MIN_REPORTS of the caller's OWN-CREATED active reports of the last
         FREQUENT_WINDOW (most reports first, then most recent, then name);
      2. then the people of the caller's most recent own report (any age), for authors who file rarely.
    Capped at FREQUENT_POOL. Reports where the caller was merely a participant are never used, so no colleague's
    report/labor rows can leak; ids and names only (no minutes). Every person is re-checked with
    `participant_filter` for the report's group (the same single eligibility rule as the candidate list and the
    create check); the author and inactive users are never suggested."""
    if (equipment_id is None) == (group_id is None):
        raise DomainError("equipment_or_group_required", 422)
    if equipment_id is not None:
        _, group = await _equipment_for_report(db, principal, equipment_id, lock=False)
    else:
        group = await _group_for_report(db, principal, group_id, lock=False)
    policy = await get_report_entry_policy(db)
    eligible = and_(participant_filter(principal, policy, group.id), User.id != principal.user_id)
    own = and_(Report.created_by == principal.user_id, Report.is_active.is_(True))
    since = datetime.now(timezone.utc) - FREQUENT_WINDOW
    reports_n = func.count(func.distinct(Report.id))
    rows = (await db.execute(
        select(User.id, User.full_name)
        .join(ReportParticipant, ReportParticipant.user_id == User.id)
        .join(Report, Report.id == ReportParticipant.report_id)
        .where(own, Report.created_at >= since, eligible)
        .group_by(User.id, User.full_name).having(reports_n >= FREQUENT_MIN_REPORTS)
        .order_by(reports_n.desc(), func.max(Report.created_at).desc(), User.full_name, User.id)
        .limit(FREQUENT_POOL))).all()
    ranked = [(i, n) for i, n in rows]

    if len(ranked) < FREQUENT_POOL:
        last_id = (await db.execute(
            select(Report.id).where(own).order_by(Report.created_at.desc(), Report.id.desc()).limit(1))).scalar_one_or_none()
        if last_id is not None:
            stmt = (select(User.id, User.full_name)
                    .join(ReportParticipant, ReportParticipant.user_id == User.id)
                    .where(ReportParticipant.report_id == last_id, eligible))
            if ranked:
                stmt = stmt.where(User.id.notin_([i for i, _ in ranked]))
            ranked += [(i, n) for i, n in (await db.execute(
                stmt.order_by(User.full_name, User.id).limit(FREQUENT_POOL - len(ranked)))).all()]
    return {"suggestions": [{"id": i, "full_name": n} for i, n in ranked]}


async def entry_config(db: AsyncSession, principal: Principal) -> dict:
    policy = await get_report_entry_policy(db)
    groups = (await db.execute(apply_group_scope(select(Group).where(Group.is_active.is_(True)), principal,
                                                 Capability.REPORT_CREATE).order_by(Group.code))).scalars()
    favorites_only = (await db.execute(select(UserReportPreference.favorites_only)
                                       .where(UserReportPreference.user_id == principal.user_id))).scalar_one_or_none()
    return {
        "favorites_only": bool(favorites_only), "max_favorite_people": await get_favorite_people_max(db),
        "default_labor_minutes": policy.default_labor_minutes, "max_participant_minutes": MAX_PARTICIPANT_MINUTES,
        "max_participants": MAX_PARTICIPANTS, "max_description_length": MAX_DESCRIPTION_LENGTH,
        "future_tolerance_minutes": int(FUTURE_TOLERANCE.total_seconds() // 60),
        "failure_advisory_minutes": await get_failure_advisory_minutes(db),
        "groups": [{"id": g.id, "code": g.code, "name": g.name} for g in groups],
    }


def _clean_description(raw: str) -> str:
    text = "\n".join(line.rstrip() for line in raw.replace("\r\n", "\n").replace("\r", "\n").strip().split("\n"))
    if not text or len(text) > MAX_DESCRIPTION_LENGTH:
        raise DomainError("invalid_description", 422, max_length=MAX_DESCRIPTION_LENGTH)
    return text


async def _next_number(db: AsyncSession, group_id: int, year: int) -> int:
    insert = pg_insert if db.get_bind().dialect.name == "postgresql" else sqlite_insert
    await db.execute(
        insert(ReportSequence).values(group_id=group_id, jalali_year=year, last_number=0)
        .on_conflict_do_nothing(index_elements=["group_id", "jalali_year"])
    )
    return (await db.execute(
        update(ReportSequence).where(ReportSequence.group_id == group_id, ReportSequence.jalali_year == year)
        .values(last_number=ReportSequence.last_number + 1).returning(ReportSequence.last_number)
    )).scalar_one()


async def _existing_by_key(db: AsyncSession, principal: Principal, key: str | None) -> dict | None:
    """The report this author already created with this idempotency key, as the same response a fresh creation gives."""
    if not key:
        return None
    report = (await db.execute(select(Report).where(Report.created_by == principal.user_id,
                                                    Report.client_request_id == key))).scalar_one_or_none()
    if report is None:
        return None
    equipment = (await db.get(Equipment, report.equipment_id)) if report.equipment_id else None
    group = await db.get(Group, report.group_id)
    rows = (await db.execute(select(ReportParticipant.user_id, User.full_name, ReportParticipant.minutes)
                             .join(User, User.id == ReportParticipant.user_id)
                             .where(ReportParticipant.report_id == report.id).order_by(ReportParticipant.id))).all()
    return {
        "id": report.id, "report_number": report.report_number,
        "equipment_id": equipment.id if equipment else None, "equipment_code": equipment.equipment_code if equipment else None,
        "group_id": group.id, "group_code": group.code, "report_type_id": report.report_type_id, "is_general": report.is_general,
        "event_datetime": report.event_datetime, "created_at": report.created_at,
        "ended_at": report.ended_at, "time_unknown": report.time_unknown, "description": report.description,
        "participants": [{"user_id": u, "full_name": n, "minutes": m} for u, n, m in rows],
        "part_lines": (await report_parts.read_lines(db, [report.id]))[report.id],
        "episode_id": report.episode_id, "episode_role": report.episode_role, "followup_requested": report.followup_requested,
        "source_report_id": report.source_report_id, "already_created": True,
        "attached_request": await report_attached.filed_with(db, report),
    }


async def _lost_race_or_conflict(db: AsyncSession, principal: Principal, body: ReportCreate) -> dict:
    """Two attempts with the same key raced and the other one won: hand back ITS report (our transaction, including the
    sequence increment, is rolled back). Anything else (unique report_number) is the last line of defence."""
    await db.rollback()
    winner = await _existing_by_key(db, principal, body.client_request_id)
    if winner is not None:
        return winner
    raise DomainError("report_number_conflict", 409)


async def create_report(db: AsyncSession, principal: Principal, body: ReportCreate) -> dict:
    try:
        return await _create(db, principal, body)
    except BaseException:
        await db.rollback()  # nothing half-written, and the sequence counter is released with it
        raise


async def _create(db: AsyncSession, principal: Principal, body: ReportCreate) -> dict:
    earlier = await _existing_by_key(db, principal, body.client_request_id)  # a retry of an attempt that already succeeded
    if earlier is not None:
        return earlier
    now = datetime.now(timezone.utc)
    description = _clean_description(body.description)
    attached = body.attached_request
    if attached is not None:
        if body.source_report_id is not None:  # that would be a request made from a request
            raise DomainError("source_not_eligible", 422)
        try:
            attached_description = _clean_description(attached.description)
        except DomainError as error:
            error.extra["in_request"] = True
            raise
        if not attached.part_lines:
            raise DomainError("part_lines_required", 422, in_request=True)

    # Lock order (global, deadlock-free): equipment -> report type(s) -> group (explicit-group path only) -> source report -> draft -> open episode -> chip list items (FAILURE only) -> sequence.
    equipment = group = None
    # A built-in kind never changes, so peeking at it before the locks is safe: it only picks the equipment lock mode.
    kind = (await db.execute(select(ReportType.kind).where(ReportType.id == body.report_type_id))).scalar_one_or_none()
    # A material request is dated by the SERVER (Supervisor, 2026-12-26): whatever times the client sends are ignored.
    if kind in report_links.SERVER_DATED_KINDS:
        event, sent_end, date_only = now, None, False
    else:
        event, sent_end, date_only = body.event_datetime.astimezone(timezone.utc), body.ended_at, body.time_unknown
    if not date_only and event > now + FUTURE_TOLERANCE:  # a date-only report is checked by its date in resolve_timing
        raise DomainError("event_in_future", 422)
    source_group_id = None
    equipment_id = body.equipment_id
    if body.source_report_id is not None:  # the request's equipment, group and stop are the source's, not the client's
        if kind != "MATERIAL_REQUEST":
            raise DomainError("source_not_allowed", 422)
        source_equipment_id, source_group_id = await report_links.locate(db, principal, body.source_report_id)
        if (body.equipment_id not in (None, source_equipment_id) or body.group_id not in (None, source_group_id)
                or body.expected_episode_id is not None):
            raise DomainError("source_mismatch", 422)
        equipment_id = source_equipment_id
    if equipment_id is not None and source_group_id is not None:
        # No scope check on the equipment: it may have moved on, and the right to file follows the source's group.
        equipment = (await db.execute(select(Equipment).where(Equipment.id == equipment_id).with_for_update(read=True)
                                      .execution_options(populate_existing=True))).scalar_one()
        if not equipment.is_active:
            raise DomainError("equipment_inactive", 409)
        # The group may have lost its last equipment and been deactivated since; no new report goes into it.
        group = (await db.execute(select(Group).where(Group.id == source_group_id).with_for_update(read=True)
                                  .execution_options(populate_existing=True))).scalar_one()
        if not group.is_active:
            raise DomainError("group_inactive", 409)
    elif equipment_id is not None:
        equipment, group = await _equipment_for_report(db, principal, equipment_id, lock=True, exclusive=kind == "FAILURE")
        if body.group_id is not None and body.group_id != group.id:
            raise DomainError("group_mismatch", 422)

    rtype = (await db.execute(select(ReportType).where(ReportType.id == body.report_type_id)
                              .with_for_update(read=True))).scalar_one_or_none()
    if rtype is None:
        raise DomainError("report_type_not_found", 404)
    if not rtype.is_active:
        raise DomainError("report_type_inactive", 409)
    request_type = await report_attached.lock_type(db) if attached is not None else None

    if equipment is not None and rtype.equipment_mode == "NONE":
        raise DomainError("equipment_not_allowed", 422)
    if equipment is None:
        if rtype.equipment_mode == "REQUIRED":
            raise DomainError("equipment_required", 422)
        group = await _group_for_report(db, principal, source_group_id or body.group_id, lock=True)

    if rtype.labor_mode == "NONE" and body.participants:
        raise DomainError("labor_not_allowed", 422)
    if rtype.labor_mode == "REQUIRED" and not body.participants:
        raise DomainError("labor_required", 422)

    event, ended, time_unknown = resolve_timing(
        rtype, event=event, ended_at=sent_end, time_unknown=date_only, now=now,
        minutes_by_user=[(p.user_id, p.minutes) for p in body.participants], future_limit=now + FUTURE_TOLERANCE)

    if rtype.kind == "MONITORING" and equipment is not None:
        try:
            await monitoring_stops.check(db, equipment_id=equipment.id, group_id=group.id, event=event, ended=ended,
                                         date_only=time_unknown, confirmed=body.confirm_stopped)
        except DomainError:
            earlier = await _existing_by_key(db, principal, body.client_request_id)  # a retry of a stored report
            if earlier is not None:
                await db.rollback()
                return earlier
            raise

    is_failure_kind = rtype.kind == "FAILURE"
    # A material request may name the stop its author saw (the «request part» button of an open episode).
    is_request = rtype.kind == "MATERIAL_REQUEST"
    stray_episode = body.expected_episode_id is not None and not (is_request and equipment is not None)
    if not is_failure_kind and (body.failure_outcome is not None or stray_episode
                                or body.failure_causes or body.restore_actions or body.stop_notice_only
                                or body.stop_started_at is not None or body.expected_failure_causes is not None):
        raise DomainError("failure_outcome_not_allowed", 422)

    if rtype.followup_mode == "NONE" and body.needs_followup:
        raise DomainError("followup_not_allowed", 422)
    # One kind, one purpose (Supervisor, 2026-12-27): lines mean «consumed» on failure work and «needed» on a material
    # request; no other report takes any.
    if body.part_lines and (rtype.kind not in ("FAILURE", "MATERIAL_REQUEST") or body.stop_notice_only):
        raise DomainError("part_lines_not_allowed", 422)
    if is_request and not body.part_lines:
        raise DomainError("part_lines_required", 422)
    followup = rtype.followup_mode == "REQUIRED" or body.needs_followup

    user_ids = [p.user_id for p in body.participants]
    if len(set(user_ids)) != len(user_ids):
        raise DomainError("participant_duplicate", 422)
    policy = await get_report_entry_policy(db)
    allowed = set((await db.execute(
        select(User.id).where(User.id.in_(user_ids), participant_filter(principal, policy, group.id))
    )).scalars())
    rejected = sorted(set(user_ids) - allowed)
    if rejected:
        raise DomainError("participant_not_allowed", 422, user_ids=rejected)

    source_stop_id = None
    if body.source_report_id is not None:
        earlier = await _existing_by_key(db, principal, body.client_request_id)  # a retry that waited behind the winner
        if earlier is not None:
            await db.rollback()
            return earlier
        _, source_stop_id = await report_links.lock_source(db, body.source_report_id, equipment_id=equipment_id)

    if body.draft_id is not None:  # lock the named draft: a double-submit finds it gone -> 404, no 2nd report
        draft = (await db.execute(select(ReportDraft).where(ReportDraft.id == body.draft_id,
                                                            ReportDraft.user_id == principal.user_id)
                                  .with_for_update())).scalar_one_or_none()
        if draft is None:
            # A parallel attempt with the SAME key may have created the report and consumed this draft while we waited for its
            # lock: then this is a retry of a successful submission, not a missing draft — hand back that report.
            raced = await _existing_by_key(db, principal, body.client_request_id)
            if raced is not None:
                return raced
            raise DomainError("draft_not_found", 404)
    plan = None
    if is_failure_kind:  # equipment is REQUIRED for this kind, so it is locked above; the episode row is locked inside
        # Re-check the key now that the equipment lock is ours: an identical retry that waited behind the winner must get
        # the winner's report, not a state conflict (CodeRabbit, PR #35).
        earlier = await _existing_by_key(db, principal, body.client_request_id)
        if earlier is not None:
            await db.rollback()  # release the locks at once
            return earlier
        plan = await failure_episodes.plan_failure(db, equipment.id, group_id=group.id, outcome=body.failure_outcome,
                                                   expected_episode_id=body.expected_episode_id, event=event, ended=ended,
                                                   participant_count=len(body.participants),
                                                   causes=body.failure_causes, actions=body.restore_actions,
                                                   notice_only=body.stop_notice_only,
                                                   expected_causes=body.expected_failure_causes,
                                                   stop_started=body.stop_started_at.astimezone(timezone.utc) if body.stop_started_at else None)
    # A material request on a stopped equipment joins the running stop, whatever its event times are. Its FOR SHARE lock on
    # the equipment keeps the stop from being closed (FOR UPDATE) before this report commits.
    linked = None
    if is_request and equipment is not None and source_stop_id is None:
        linked = await failure_episodes.open_episode(db, equipment.id, lock=False)
        # Equipment moved while stopped: the old group's stop is not this group's to join (nor to reveal). Same for a
        # direct request and for one made from a topic.
        if linked is not None and linked.group_id != group.id:
            linked = None
        if body.expected_episode_id is not None and body.expected_episode_id != (linked.id if linked else None):
            earlier = await _existing_by_key(db, principal, body.client_request_id)  # a retry that waited behind the winner
            if earlier is not None:
                await db.rollback()
                return earlier
            raise DomainError("failure_state_changed", 409, open_episode_id=linked.id if linked else None)
    lines, *request_lines = await report_parts.plan_lines(
        db, body.part_lines, *([attached.part_lines] if attached else []), group_id=group.id)
    # Whatever was submitted, the author's draft(s) are consumed in the same transaction (one draft per user).
    await db.execute(delete(ReportDraft).where(ReportDraft.user_id == principal.user_id))

    year = jalali_year(now)
    number = await _next_number(db, group.id, year)
    episode = None
    if plan is not None:
        episode = failure_episodes.apply_plan(db, plan, equipment_id=equipment.id, group_id=group.id, event=event, ended=ended)
        try:
            await db.flush()  # the one-open-episode index is the last line of defence; the lock above makes a hit a bug or a foreign writer
        except IntegrityError:
            await db.rollback()
            raise DomainError("failure_state_changed", 409) from None
        failure_episodes.save_tags(db, plan, episode)
    episode_id = episode.id if episode else source_stop_id or (linked.id if linked else None)
    role = plan.role if plan else failure_episodes.REQUEST if episode_id else None
    report = Report(
        report_number=f"{report_year_prefix(year)}-{group.code}-{number:03d}",
        equipment_id=equipment.id if equipment else None, group_id=group.id,  # group_id: frozen snapshot
        report_type_id=rtype.id, is_general=rtype.equipment_mode != "REQUIRED", event_datetime=event, ended_at=ended, time_unknown=time_unknown, report_jalali_year=year,
        created_by=principal.user_id, description=description, created_at=now, client_request_id=body.client_request_id,
        episode_id=episode_id, episode_role=role,
        followup_requested=followup, source_report_id=body.source_report_id,
    )
    db.add(report)
    try:
        await db.flush()  # a unique violation (same author + key, or report_number) surfaces here, at INSERT time
    except IntegrityError:
        return await _lost_race_or_conflict(db, principal, body)
    for p in body.participants:
        db.add(ReportParticipant(report_id=report.id, user_id=p.user_id, minutes=p.minutes))
    for line in lines:
        db.add(ReportPart(report_id=report.id, **line))
    if plan is not None:
        failure_episodes.audit_plan(db, plan, episode, actor_id=principal.user_id, report_id=report.id)
        if plan.cause_change:
            await episode_causes.write_change(db, episode, plan.cause_change, actor_id=principal.user_id, report_id=report.id)
    request = None
    if attached is not None:
        # The stop the base report is on; a topic (on none) follows the running one, like any request on stopped equipment.
        stop_id = report.episode_id
        if stop_id is None and equipment is not None:
            running = await failure_episodes.open_episode(db, equipment.id, lock=False)
            # As for a topic source: never the stop of another group (the equipment moved while it was open).
            stop_id = running.id if running and running.group_id == report.group_id else None
        request = await report_attached.file(
            db, base=report, base_kind=rtype.kind, rtype=request_type, description=attached_description,
            lines=request_lines[0], stop_id=stop_id,
            report_number=f"{report_year_prefix(year)}-{group.code}-{await _next_number(db, group.id, year):03d}")
    add_audit(db, actor_id=principal.user_id, action="report.create", entity_type="report", entity_id=report.id,
              metadata={"report_number": report.report_number, "equipment_id": equipment.id if equipment else None,
                        "group_id": group.id, "report_type_id": rtype.id, "is_general": report.is_general,
                        "labor_mode": rtype.labor_mode, "event_datetime": event.isoformat(),
                        "ended_at": ended.isoformat() if ended else None, "time_unknown": time_unknown,
                        "participant_count": len(body.participants), "part_line_count": len(lines),
                        "total_minutes": sum(p.minutes for p in body.participants),
                        "from_draft": body.draft_id is not None,
                        "episode_id": report.episode_id, "episode_role": report.episode_role,
                        "stop_notice_only": body.stop_notice_only,
                        "stop_started_at": plan.stop_started.isoformat() if plan and plan.stop_started else None,
                        "followup_requested": followup, "source_report_id": body.source_report_id})
    try:
        await db.commit()
    except IntegrityError:
        return await _lost_race_or_conflict(db, principal, body)

    names = dict((await db.execute(select(User.id, User.full_name).where(User.id.in_(user_ids)))).all())
    stored = (await report_parts.read_lines(db, [report.id]))[report.id]
    return {
        "id": report.id, "report_number": report.report_number,
        "equipment_id": equipment.id if equipment else None,
        "equipment_code": equipment.equipment_code if equipment else None,
        "group_id": group.id, "group_code": group.code, "report_type_id": rtype.id, "is_general": report.is_general, "event_datetime": report.event_datetime, "created_at": report.created_at,
        "ended_at": report.ended_at, "time_unknown": report.time_unknown, "description": report.description,
        "participants": [{"user_id": p.user_id, "full_name": names[p.user_id], "minutes": p.minutes}
                         for p in body.participants],
        "part_lines": stored,
        "episode_id": report.episode_id, "episode_role": report.episode_role,
        "followup_requested": report.followup_requested, "source_report_id": report.source_report_id,
        "attached_request": None if request is None else {"id": request.id, "report_number": request.report_number},
        "already_created": False,
    }


async def failure_state(db: AsyncSession, principal: Principal, equipment_id: int) -> dict:
    """Open stop of an equipment the caller may file in (not yours == missing -> 404). Times only, no people or labor."""
    # FOR SHARE: an equipment move (FOR UPDATE) cannot commit between the scope check and the episode read, so the answer
    # always belongs to the group the caller was checked against (CodeRabbit, PR #35).
    equipment, _ = await _equipment_for_report(db, principal, equipment_id, lock=True)
    episode = await failure_episodes.open_episode(db, equipment.id, lock=False)
    if episode is None:
        return {"equipment_id": equipment.id, "open_episode": None}
    # The causes: the restore form shows them and may change them (kpi-cause-edit).
    causes = (await episode_tags.read(db, [episode.id])).get((episode.id, episode_tags.CAUSE), [])
    return {"equipment_id": equipment.id,
            "open_episode": {"id": episode.id, "started_at": episode.started_at,
                             "start_entered_at_restore": episode.start_entered_at_restore, "causes": causes,
                             "cause_group_id": episode_causes.option_group(episode, equipment.group_id)}}


async def equipment_quick_pick(db: AsyncSession, principal: Principal, limit: int) -> dict:
    """The caller's OWN most recent / most used equipment (active, still in scope). Own reports only."""
    used = (
        select(Report.equipment_id.label("eid"), func.max(Report.created_at).label("last_at"),
               func.count().label("n"))
        .where(Report.created_by == principal.user_id, Report.is_active.is_(True))
        .group_by(Report.equipment_id).subquery()
    )
    base = apply_equipment_scope(
        select(Equipment, Group, used.c.last_at, used.c.n)
        .join(used, used.c.eid == Equipment.id).join(Group, Group.id == Equipment.group_id)
        .where(Equipment.is_active.is_(True)),
        principal, Capability.REPORT_CREATE,
    )

    def rows(order) -> list[dict]:
        return [
            {"id": e.id, "equipment_code": e.equipment_code, "group_id": g.id, "group_code": g.code,
             "description": e.description}
            for e, g, _, _ in order
        ]

    recent = (await db.execute(base.order_by(used.c.last_at.desc(), Equipment.id).limit(limit))).all()
    frequent = (await db.execute(base.order_by(used.c.n.desc(), used.c.last_at.desc(), Equipment.id).limit(limit))).all()
    return {"recent": rows(recent), "frequent": rows(frequent)}
