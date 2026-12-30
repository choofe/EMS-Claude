"""Redesign Ra — built-in report kinds: protection, constraints, listing (SQLite, real routers + real login)."""
import pytest
from sqlalchemy.exc import IntegrityError

import app.models as m
from app.core.report_kinds import KIND_CODES, SYSTEM_KINDS
from tests import factories as f

pytestmark = pytest.mark.asyncio


async def seeded(db):
    return {c: await f.system_type(db, c) for c in KIND_CODES}


async def test_four_kinds_with_the_agreed_names_and_modes(db):
    kinds = await seeded(db)
    assert [k.name_fa for k in SYSTEM_KINDS] == ["خرابی", "پایش", "درخواست متریال", "موضوعی"]
    assert kinds["MATERIAL_REQUEST"].followup_mode == "REQUIRED" and kinds["MATERIAL_REQUEST"].equipment_mode == "OPTIONAL"
    assert kinds["MONITORING"].labor_mode == "REQUIRED" and kinds["MONITORING"].equipment_mode == "OPTIONAL"
    assert kinds["FAILURE"].is_failure and not kinds["MONITORING"].is_failure


async def test_listing_shows_system_flag_and_kind(api, db, world):
    await seeded(db)
    await db.commit()
    rows = {t["code"]: t for t in (await api.get("/report-types", "ali")).json()}
    assert rows["FAILURE"]["is_system"] is True and rows["FAILURE"]["kind"] == "FAILURE"
    assert rows["TOPIC"]["followup_mode"] == "OPTIONAL"


async def test_manager_created_type_is_never_system(api, db, world):
    r = await api.post("/report-types", "boss", json={"code": "PERIODIC", "name_fa": "سرویس دوره‌ای"})
    assert r.status_code == 201 and r.json()["is_system"] is False and r.json()["kind"] is None
    for forged in ({"is_system": True}, {"kind": "FAILURE"}):  # the API accepts neither field
        bad = await api.post("/report-types", "boss", json={"code": "FORGED", "name_fa": "x", **forged})
        assert bad.status_code == 422


async def test_system_type_cannot_be_deactivated(api, db, world):
    tid = (await f.system_type(db, "FAILURE")).id
    await db.commit()
    r = await api.post(f"/report-types/{tid}/deactivate", "boss")
    assert r.status_code == 409 and r.json()["detail"] == {"code": "system_report_type_locked", "fields": ["is_active"]}
    assert (await api.get("/report-types", "boss")).json()[0]["is_active"] is True
    assert (await api.post(f"/report-types/{tid}/activate", "boss")).status_code == 200  # a no-op, never harmful


async def test_system_type_only_help_text_is_editable(api, db, world):
    tid = (await f.system_type(db, "MONITORING")).id
    await db.commit()
    for change in ({"name_fa": "چیز دیگر"}, {"is_failure": True}, {"labor_mode": "NONE"}, {"equipment_mode": "REQUIRED"}):
        r = await api.patch(f"/report-types/{tid}", "boss", json=change)
        assert r.status_code == 409 and r.json()["detail"]["code"] == "system_report_type_locked", change
    same = await api.patch(f"/report-types/{tid}", "boss", json={"name_fa": "پایش", "labor_mode": "REQUIRED"})
    assert same.status_code == 200  # values equal to the current ones change nothing
    ok = await api.patch(f"/report-types/{tid}", "boss", json={"help_fa": "راهنما"})
    assert ok.status_code == 200 and ok.json()["help_fa"] == "راهنما" and ok.json()["name_fa"] == "پایش"


async def test_non_manager_cannot_touch_types_at_all(api, db, world):
    tid = (await f.system_type(db, "TOPIC")).id
    await db.commit()
    assert (await api.patch(f"/report-types/{tid}", "exp", json={"help_fa": "x"})).status_code == 403
    assert (await api.post(f"/report-types/{tid}/deactivate", "aud")).status_code == 403


async def test_database_keeps_system_flag_and_kind_together(db):
    await f.system_type(db, "TOPIC")
    await db.flush()
    bad = [
        m.ReportType(code="A1", name_fa="n", is_system=True),                       # system without a kind
        m.ReportType(code="A2", name_fa="n", is_system=False, kind="TOPIC"),         # kind without the system flag
        m.ReportType(code="A3", name_fa="n", is_system=True, kind="OTHER"),          # unknown kind
        m.ReportType(code="A4", name_fa="n", is_system=True, kind="TOPIC"),          # a second row of the same kind
        m.ReportType(code="A5", name_fa="n", followup_mode="SOMETIMES"),             # unknown follow-up mode
    ]
    for obj in bad:
        db.add(obj)
        with pytest.raises(IntegrityError):
            await db.flush()
        await db.rollback()
        await f.system_type(db, "TOPIC")  # the rollback removed the unflushed-but-seeded row's session state
        await db.flush()
