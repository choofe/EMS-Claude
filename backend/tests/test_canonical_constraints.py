"""The canonical-form CHECK constraints must exist in the MODELS (what SQLite tests and create_all use) AND match the
migration (what PostgreSQL gets). Alembic autogenerate does not compare CHECK constraints, so this guards the drift."""
import importlib.util
import pathlib

import pytest
from sqlalchemy.exc import IntegrityError

import app.models as m
from app.db.base import Base
from tests import factories as f


def _migration_targets():
    path = next(pathlib.Path("alembic/versions").glob("c4a9d7e2b610_*.py"))
    spec = importlib.util.spec_from_file_location("mig_c4a9", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod._TARGETS


# CHECKs that are NOT canonical-form rules and live in their own migration (checked in test_report_creation.py
# and tests/postgres/test_report_creation_pg.py): labor minutes range (Phase 6, f6c3d9a7b104); favorite_people no-self-star
# (Phase 6d, d0b8c4f1a539; checked in tests/test_favorite_people.py).
_OTHER_CHECKS = {"ck_report_participants_minutes_range", "ck_report_types_labor_mode_valid",
                 "ck_reports_equipment_or_general", "ck_report_types_equipment_mode_valid",
                 "ck_favorite_people_not_self",
                 # personnel phase Pa (e1c7b2d9f640; checked in tests/test_personnel_foundation.py)
                 "ck_users_login_all_or_none", "ck_users_login_enabled_needs_profile",
                 "ck_users_personnel_code_range", "ck_users_mobile_format",
                 # redesign Ra (e7c3a9d5b184; checked in tests/test_report_kinds.py and tests/test_report_timing.py)
                 "ck_report_types_followup_mode_valid", "ck_report_types_kind_valid", "ck_report_types_system_iff_kind",
                 "ck_reports_ended_after_start", "ck_reports_time_unknown_no_end",
                 # redesign Rb (a8d4c1e7f963; checked in tests/test_failure_episodes.py)
                 "ck_failure_episodes_ended_after_start", "ck_reports_episode_role_valid",
                 # redesign-lists (b9e5d2f8a074; checked in tests/test_episode_lists.py)
                 "ck_episode_tags_kind_valid", "ck_episode_tags_position_valid", "ck_episode_tags_kind_matches_list",
                 "ck_episode_tags_item_xor_text",
                 # redesign-followup (c7f2a9d4e610; checked in tests/test_followup.py)
                 "ck_reports_followup_mark_valid",
                 # redesign-parts-lines (c1e5f7a9d360; checked in tests/test_report_parts.py)
                 "ck_report_parts_part_or_other", "ck_report_parts_quantity_positive",
                 # redesign-request-link (f5b8d3c1a927; checked in tests/postgres/test_request_link_pg.py)
                 "ck_reports_source_not_self"}


def test_model_check_constraints_match_the_migration():
    declared = {
        c.name for t in Base.metadata.tables.values() for c in t.constraints if c.name and c.name.startswith("ck_")
    } - _OTHER_CHECKS
    assert declared == {name for _t, _c, _fn, name in _migration_targets()}


async def test_database_rejects_non_canonical_values(db):
    group = await f.group(db, "ELV")
    role = await f.role(db, "USER")
    await db.commit()
    gid, rid = group.id, role.id
    bad = [
        m.User(username="Bad", hashed_password="x", full_name="B", role_id=rid),
        m.Equipment(equipment_code="x-1", group_id=gid),
        m.Group(code="lower", name="n"),
        m.ReportType(code="lower_type", name_fa="n", is_failure=False),
    ]
    for obj in bad:
        db.add(obj)
        with pytest.raises(IntegrityError):
            await db.flush()
        await db.rollback()
