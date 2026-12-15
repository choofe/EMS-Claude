"""Sub-phase Pm: stricter own-password rule for MANAGEMENT/AUDITOR, default administrator, emergency reset."""
import json
from datetime import datetime, timezone

import pytest
from sqlalchemy import func, select

import app.models as m
from app.api.router import API_ROUTERS
from app.core.config import Settings
from app.core.password_policy import STRICT_PASSWORD_ROLES, validate_password
from app.core.security import hash_password, verify_password
from app.services import auth_service, bootstrap, user_admin
from app.services.auth_service import InvalidCredentials, PasswordPolicyError
from tests import factories as f

WEAK = "correct-horse-battery"          # fine for an ordinary account, too weak for a manager
STRONG = "Str0ng-Manager-Pass!"


# Every bootstrap setting is passed explicitly: `_env_file=None` stops only the .env file, so an exported
# DEFAULT_ADMIN_PASSWORD (or a reset variable) in the process environment would otherwise leak into these tests.
BOOTSTRAP_DEFAULTS = dict(
    default_admin_username="admin", default_admin_password=None,
    emergency_reset_username=None, emergency_reset_password=None, emergency_reset_id=None,
)


def cfg(**kw) -> Settings:
    return Settings(_env_file=None, **{**BOOTSTRAP_DEFAULTS, **kw})


# ------------------------------------------------------------------ policy

def test_strict_roles_are_exactly_management_and_auditor():
    assert STRICT_PASSWORD_ROLES == {"MANAGEMENT", "AUDITOR"}


@pytest.mark.parametrize("pw,missing", [
    ("alllowercase1!", "needs_upper"), ("ALLUPPERCASE1!", "needs_lower"),
    ("NoDigitsHere!!", "needs_digit"), ("NoSymbolsHere12", "needs_symbol"),
])
def test_strict_rule_names_the_missing_class(pw, missing):
    errors = validate_password(pw, username="boss", min_length=8, strict=True)
    assert errors == [missing]
    assert validate_password(pw, username="boss", min_length=8) == []   # ordinary accounts: unchanged


def test_strict_length_is_ten_even_if_the_setting_is_lower_and_follows_a_higher_setting():
    assert "too_short" in validate_password("Aa1!aaaa", username="b", min_length=8, strict=True)       # 8 chars
    assert validate_password("Aa1!aaaaaa", username="b", min_length=8, strict=True) == []              # 10 chars
    assert "too_short" in validate_password("Aa1!aaaaaaaaaa", username="b", min_length=16, strict=True)


def test_a_space_is_not_a_symbol():
    assert validate_password("Aa1 aaaaaaa", username="b", min_length=8, strict=True) == ["needs_symbol"]


# ------------------------------------------------------------------ where the rule applies

async def test_create_user_final_password_for_manager_is_strict_but_temporary_one_is_not(db):
    with pytest.raises(PasswordPolicyError) as exc:
        await user_admin.create_user(db, username="mgr1", full_name="M", role_code="MANAGEMENT", password=WEAK,
                                     must_change_password=False)
    assert "needs_upper" in exc.value.errors
    # a temporary password chosen by a manager for someone else keeps the normal rule (replaced at first sign-in)
    await user_admin.create_user(db, username="mgr2", full_name="M", role_code="MANAGEMENT", password=WEAK,
                                 must_change_password=True)
    await user_admin.create_user(db, username="usr1", full_name="U", role_code="USER", password=WEAK,
                                 must_change_password=False)


async def test_manager_reset_of_a_manager_follows_the_normal_rule(db):
    await f.user(db, "boss", "MANAGEMENT")
    await db.commit()
    await user_admin.reset_password(db, username="boss", password=WEAK)
    assert (await db.execute(select(m.User.must_change_password).where(m.User.username == "boss"))).scalar_one()


async def test_change_password_strict_for_manager_and_auditor_not_for_user_or_expert(world, api):
    for who, strict in (("boss", True), ("aud", True), ("ali", False), ("exp", False)):
        token = await api.token(who)
        r = await api.post("/auth/change-password", headers={"Authorization": f"Bearer {token}"},
                           json={"current_password": f.PASSWORD, "new_password": WEAK + "-xyz"})
        if strict:
            assert r.status_code == 422, who
            assert set(r.json()["detail"]["errors"]) == {"needs_upper", "needs_digit"}, who
        else:
            assert r.status_code == 200, who


async def test_change_password_accepts_a_strong_manager_password(world, api):
    token = await api.token("boss")
    r = await api.post("/auth/change-password", headers={"Authorization": f"Bearer {token}"},
                       json={"current_password": f.PASSWORD, "new_password": STRONG})
    assert r.status_code == 200 and r.json()["must_change_password"] is False


async def _login(api, username, password):
    return await api.post("/auth/login", json={"username": username, "password": password})


async def test_login_forces_a_change_for_a_manager_whose_password_is_below_the_strict_rule(world, api, db):
    for name in ("boss", "aud", "ali"):
        (await db.execute(select(m.User).where(m.User.username == name))).scalar_one().hashed_password = hash_password(WEAK)
    await db.commit()
    assert (await _login(api, "boss", WEAK)).json()["must_change_password"] is True
    assert (await _login(api, "aud", WEAK)).json()["must_change_password"] is True
    assert (await _login(api, "ali", WEAK)).json()["must_change_password"] is False
    actions = (await db.execute(select(m.AuditLog.action, m.AuditLog.entity_id)
                                .where(m.AuditLog.action == "auth.password_change_required"))).all()
    assert len(actions) == 2


async def test_promotion_to_management_forces_a_change_at_next_sign_in(world, api, db):
    ali = (await db.execute(select(m.User).where(m.User.username == "ali"))).scalar_one()
    ali.hashed_password = hash_password(WEAK)
    ali.role_id = (await f.role(db, "MANAGEMENT")).id
    await db.commit()
    assert (await _login(api, "ali", WEAK)).json()["must_change_password"] is True


async def test_login_does_not_force_a_manager_who_already_meets_the_rule(world, api):
    assert (await _login(api, "boss", f.PASSWORD)).json()["must_change_password"] is False


# ------------------------------------------------------------------ default administrator

async def test_default_admin_not_created_without_a_password(db):
    assert await bootstrap.ensure_default_admin(db, cfg()) is False
    assert (await db.execute(select(func.count()).select_from(m.User))).scalar_one() == 0


async def test_default_admin_created_on_an_empty_table_with_forced_change_and_no_strength_check(db):
    assert await bootstrap.ensure_default_admin(db, cfg(default_admin_password="123456")) is True
    u = (await db.execute(select(m.User))).scalar_one()
    role = await f.role(db, "MANAGEMENT")
    assert (u.username, u.role_id, u.full_name) == ("admin", role.id, "مدیر سامانه")
    assert u.must_change_password is True and u.login_enabled and u.is_active
    assert u.personnel_code is None and u.mobile is None
    assert verify_password(u.hashed_password, "123456")
    row = (await db.execute(select(m.AuditLog).where(m.AuditLog.action == "auth.default_admin_created"))).scalar_one()
    assert row.entity_id == u.id and "123456" not in json.dumps(row.metadata_json)


async def test_default_admin_username_comes_from_the_environment_and_is_canonicalised(db):
    assert await bootstrap.ensure_default_admin(db, cfg(default_admin_username=" Root ", default_admin_password="pw")) is True
    assert (await db.execute(select(m.User.username))).scalar_one() == "root"


async def test_default_admin_ignored_when_any_user_exists_even_a_person_without_a_profile(db):
    await f.person(db, "Ali", "Rezai", code=1, mobile="09120000001", active=False)
    await db.commit()
    assert await bootstrap.ensure_default_admin(db, cfg(default_admin_password="x")) is False
    assert (await db.execute(select(func.count()).select_from(m.User))).scalar_one() == 1


async def test_default_admin_is_created_only_once(db):
    c = cfg(default_admin_password="x")
    assert await bootstrap.ensure_default_admin(db, c) is True
    assert await bootstrap.ensure_default_admin(db, c) is False
    assert (await db.execute(select(func.count()).select_from(m.User))).scalar_one() == 1


async def test_default_admin_with_an_invalid_username_creates_nothing(db):
    assert await bootstrap.ensure_default_admin(db, cfg(default_admin_username="bad name!", default_admin_password="x")) is False
    assert (await db.execute(select(func.count()).select_from(m.User))).scalar_one() == 0


def test_blank_environment_values_count_as_unset():
    c = cfg(default_admin_password="  ", emergency_reset_password="", emergency_reset_username=" ", emergency_reset_id="")
    assert c.default_admin_password is None and c.emergency_reset_password is None
    assert c.emergency_reset_username is None and c.emergency_reset_id is None


def test_passwords_never_appear_in_the_settings_repr():
    c = cfg(default_admin_password="SuperSecret1", emergency_reset_password="SuperSecret2")
    assert "SuperSecret" not in repr(c) and "SuperSecret" not in str(c)


# ------------------------------------------------------------------ the forced change cannot be bypassed

async def test_default_admin_can_do_nothing_but_change_the_password_until_it_does(db, api):
    await bootstrap.ensure_default_admin(db, cfg(default_admin_password="123456"))
    r = await _login(api, "admin", "123456")
    assert r.status_code == 200 and r.json()["must_change_password"] is True
    h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    checked = 0
    for router in API_ROUTERS:
        for route in router.routes:
            if route.path.startswith(("/auth", "/health")):
                continue
            path = "/".join("1" if p.startswith("{") else p for p in route.path.split("/"))
            for method in route.methods - {"HEAD", "OPTIONS"}:
                resp = await api.call(method, path, headers=h, json={})
                assert resp.status_code == 403 and resp.json() == {"detail": "password_change_required"}, (method, path, resp.status_code)
                checked += 1
    assert checked > 50
    done = await api.post("/auth/change-password", headers=h, json={"current_password": "123456", "new_password": "weakpass"})
    assert done.status_code == 422                                   # still a manager: the strict rule applies
    done = await api.post("/auth/change-password", headers=h, json={"current_password": "123456", "new_password": STRONG})
    assert done.status_code == 200 and done.json()["must_change_password"] is False
    assert (await api.get("/users", headers={"Authorization": f"Bearer {done.json()['access_token']}"})).status_code == 200


async def test_default_admin_cannot_keep_a_session_alive_by_refreshing_before_the_change(db, api):
    await bootstrap.ensure_default_admin(db, cfg(default_admin_password="123456"))
    assert (await _login(api, "admin", "123456")).json()["must_change_password"] is True
    again = await api.post("/auth/refresh", headers={"X-Requested-With": "ems-web"})
    assert again.status_code == 401          # the account may only change its password or sign out (auth_service)


# ------------------------------------------------------------------ emergency reset

def reset_cfg(**kw) -> Settings:
    base = dict(emergency_reset_username="boss", emergency_reset_password="Temp-Reset-1", emergency_reset_id="r1")
    return cfg(**{**base, **kw})


async def test_reset_does_nothing_without_variables_and_refuses_partial_sets(world, db):
    assert await bootstrap.apply_emergency_reset(db, cfg()) is False
    for missing in ("emergency_reset_username", "emergency_reset_password", "emergency_reset_id"):
        assert await bootstrap.apply_emergency_reset(db, reset_cfg(**{missing: None})) is False
    assert (await db.execute(select(func.count()).select_from(m.SystemSetting)
                             .where(m.SystemSetting.key == bootstrap.RESET_ID_KEY))).scalar_one() == 0


async def test_reset_replaces_the_password_forces_change_restores_access_and_ends_sessions(world, api, db):
    boss = world.boss
    await api.token("boss")                                  # a live session
    boss.is_active, boss.login_enabled = False, False
    for _ in range(6):
        db.add(m.LoginAttempt(username="boss", ip="1.2.3.4", success=False, attempted_at=datetime.now(timezone.utc)))
    await db.commit()
    assert await bootstrap.apply_emergency_reset(db, reset_cfg()) is True
    await db.refresh(boss)
    assert verify_password(boss.hashed_password, "Temp-Reset-1") and boss.must_change_password
    assert boss.is_active and boss.login_enabled
    tokens = (await db.execute(select(m.RefreshToken).where(m.RefreshToken.user_id == boss.id))).scalars().all()
    assert tokens and all(t.revoked_at is not None for t in tokens)
    assert (await db.execute(select(func.count()).select_from(m.LoginAttempt)
                             .where(m.LoginAttempt.username == "boss"))).scalar_one() == 0
    r = await _login(api, "boss", "Temp-Reset-1")
    assert r.status_code == 200 and r.json()["must_change_password"] is True
    row = (await db.execute(select(m.AuditLog).where(m.AuditLog.action == "auth.emergency_reset"))).scalar_one()
    assert row.entity_id == boss.id and row.actor_id is None and "Temp-Reset" not in json.dumps(row.metadata_json)


async def test_reset_touches_only_the_target(world, db):
    before = (await db.execute(select(m.User.hashed_password).where(m.User.username == "boss2"))).scalar_one()
    await bootstrap.apply_emergency_reset(db, reset_cfg())
    assert (await db.execute(select(m.User.hashed_password).where(m.User.username == "boss2"))).scalar_one() == before


async def test_the_same_reset_id_is_applied_only_once_even_after_the_person_changed_the_password(world, db):
    assert await bootstrap.apply_emergency_reset(db, reset_cfg()) is True
    boss = world.boss
    await db.refresh(boss)
    boss.hashed_password = hash_password(STRONG)
    boss.must_change_password = False
    await db.commit()
    assert await bootstrap.apply_emergency_reset(db, reset_cfg()) is False          # same id: ignored
    await db.refresh(boss)
    assert verify_password(boss.hashed_password, STRONG) and not boss.must_change_password
    assert await bootstrap.apply_emergency_reset(db, reset_cfg(emergency_reset_id="r2")) is True   # new id: applied
    await db.refresh(boss)
    assert verify_password(boss.hashed_password, "Temp-Reset-1")
    stored = (await db.execute(select(m.SystemSetting.value).where(m.SystemSetting.key == bootstrap.RESET_ID_KEY))).scalar_one()
    assert stored == "r2"


async def test_reset_for_an_unknown_username_records_nothing_so_a_corrected_retry_works(world, db):
    assert await bootstrap.apply_emergency_reset(db, reset_cfg(emergency_reset_username="nobody")) is False
    assert (await db.execute(select(func.count()).select_from(m.SystemSetting)
                             .where(m.SystemSetting.key == bootstrap.RESET_ID_KEY))).scalar_one() == 0
    assert await bootstrap.apply_emergency_reset(db, reset_cfg()) is True


async def test_reset_username_is_case_insensitive_and_a_person_without_a_profile_is_never_a_target(world, db):
    assert await bootstrap.apply_emergency_reset(db, reset_cfg(emergency_reset_username=" BOSS ")) is True
    await f.person(db, "No", "Profile", code=7, mobile="09120000007")
    await db.commit()
    assert await bootstrap.apply_emergency_reset(db, reset_cfg(emergency_reset_username="no", emergency_reset_id="r9")) is False


async def test_the_reset_marker_is_not_an_editable_or_listed_setting(world, db, api):
    await bootstrap.apply_emergency_reset(db, reset_cfg())
    keys = [s["key"] for s in (await api.get("/settings", "boss2")).json()]
    assert bootstrap.RESET_ID_KEY not in keys
    r = await api.put(f"/settings/{bootstrap.RESET_ID_KEY}", "boss2", json={"value": 1})
    assert r.status_code in (404, 422)
    assert (await db.execute(select(m.SystemSetting.value).where(m.SystemSetting.key == bootstrap.RESET_ID_KEY))).scalar_one() == "r1"


# ------------------------------------------------------------------ startup runner never raises

async def test_run_startup_tasks_logs_and_swallows_failures():
    class Boom:
        async def __aenter__(self):
            raise RuntimeError("database is down")

        async def __aexit__(self, *a):
            return False

    await bootstrap.run_startup_tasks(lambda: Boom())      # must not raise


async def test_the_application_lifespan_runs_the_startup_tasks(monkeypatch):
    import app.main as main_module

    calls = []

    async def fake():
        calls.append("ran")

    monkeypatch.setattr(main_module, "run_startup_tasks", fake)
    async with main_module.app.router.lifespan_context(main_module.app):
        assert calls == ["ran"]          # before the first request is served


def test_the_test_settings_ignore_bootstrap_variables_of_the_process_environment(monkeypatch):
    monkeypatch.setenv("DEFAULT_ADMIN_PASSWORD", "from-the-environment")
    monkeypatch.setenv("EMERGENCY_RESET_ID", "env-id")
    c = cfg()
    assert c.default_admin_password is None and c.emergency_reset_id is None
    assert cfg(default_admin_password="explicit").default_admin_password.get_secret_value() == "explicit"


# ------------------------------------------------------------------ review fixes: current role, length cap

async def test_change_password_uses_the_current_role_not_the_stale_principal(world, db):
    ali = world.ali
    principal = await auth_service.load_principal(db, ali.id)
    assert principal.role_code == "USER"
    ali.role_id = (await f.role(db, "MANAGEMENT")).id            # promoted after the request authenticated
    await db.commit()
    with pytest.raises(PasswordPolicyError) as exc:
        await auth_service.change_password(db, principal, f.PASSWORD, WEAK + "-xyz", None)
    assert {"needs_upper", "needs_digit"} <= set(exc.value.errors)
    # ...and the other direction: demoted after authenticating, the ordinary rule applies
    ali.role_id = (await f.role(db, "USER")).id
    await db.commit()
    mgr = (await db.execute(select(m.User).where(m.User.username == "boss"))).scalar_one()
    principal = await auth_service.load_principal(db, mgr.id)
    mgr.role_id = (await f.role(db, "USER")).id
    await db.commit()
    await auth_service.change_password(db, principal, f.PASSWORD, WEAK + "-xyz", None)


async def test_change_password_refuses_when_the_password_changed_after_it_was_verified(world, db, monkeypatch):
    principal = await auth_service.load_principal(db, world.ali.id)
    real = auth_service._record_attempt

    async def record_then_race(*a, **kw):
        await real(*a, **kw)
        who = (await db.execute(select(m.User).where(m.User.id == world.ali.id))).scalar_one()
        who.hashed_password = hash_password("Someone-Else-Changed-It-1")      # another session won the race
        await db.commit()

    monkeypatch.setattr(auth_service, "_record_attempt", record_then_race)
    with pytest.raises(InvalidCredentials):
        await auth_service.change_password(db, principal, f.PASSWORD, "Brand-New-Passphrase-1", None)
    await db.refresh(world.ali)
    assert verify_password(world.ali.hashed_password, "Someone-Else-Changed-It-1")


async def test_default_admin_password_longer_than_the_sign_in_limit_is_refused(db):
    assert await bootstrap.ensure_default_admin(db, cfg(default_admin_password="a" * 129)) is False
    assert (await db.execute(select(func.count()).select_from(m.User))).scalar_one() == 0
    assert await bootstrap.ensure_default_admin(db, cfg(default_admin_password="a" * 128)) is True


async def test_reset_password_longer_than_the_limit_changes_nothing_and_keeps_the_id_unused(world, db):
    before = (await db.execute(select(m.User.hashed_password).where(m.User.username == "boss"))).scalar_one()
    assert await bootstrap.apply_emergency_reset(db, reset_cfg(emergency_reset_password="a" * 129)) is False
    assert (await db.execute(select(m.User.hashed_password).where(m.User.username == "boss"))).scalar_one() == before
    assert (await db.execute(select(func.count()).select_from(m.SystemSetting)
                             .where(m.SystemSetting.key == bootstrap.RESET_ID_KEY))).scalar_one() == 0
    assert await bootstrap.apply_emergency_reset(db, reset_cfg(emergency_reset_password="a" * 128)) is True
