import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { json, makeUser, mockFetch, renderApp, resetClientState, tokenBody } from "../../test/utils";
import type { Draft, EntryConfig, ReportType } from "../../api/types";
import { buildCreateBody, causeEdit, emptyState, fromDraftPayload, toDraftPayload, validate, type FormState } from "./reportForm";

beforeEach(() => resetClientState());
afterEach(() => resetClientState());

const ts = "2026-03-20T20:30:00";
const cfg: EntryConfig = {
  favorites_only: false, max_favorite_people: 25, default_labor_minutes: 30, max_participant_minutes: 1440, max_participants: 30,
  max_description_length: 5000, future_tolerance_minutes: 5, failure_advisory_minutes: 20, groups: [{ id: 1, code: "ELV", name: "آسانسور" }],
};
const rtype = (o: Partial<ReportType> = {}): ReportType => ({ id: 1, code: "FAILURE", name_fa: "خرابی", is_failure: true, labor_mode: "OPTIONAL", equipment_mode: "REQUIRED", help_fa: null, is_system: true, kind: "FAILURE", followup_mode: "NONE", is_active: true, created_at: ts, updated_at: ts, ...o });
const monitoring = rtype({ id: 2, code: "MONITORING", name_fa: "پایش", kind: "MONITORING", is_failure: false, labor_mode: "REQUIRED" });
const equip = { id: 9, equipment_code: "ELV-001", group_id: 1, group_code: "ELV", group_name: "آسانسور", description: null, is_active: true, created_at: ts, updated_at: ts };
const ali = makeUser({ id: 2, username: "ali", full_name: "علی رضایی", role_code: "USER", role_label_fa: "کاربر", group_ids: [1] });
const item = (id: number, name: string) => ({ id, name, group_id: null, is_active: true });
const openStop = { id: 70, started_at: "2026-03-18T06:30:00Z", start_entered_at_restore: false };

const at = (o: Partial<FormState> = {}): FormState => ({ ...emptyState(), typeId: 1, equipment: equip, dateText: "1404/12/27", timeText: "10:00", description: "x", ...o });
const now = new Date("2026-03-25T00:00:00Z");
const fields = (s: FormState, t = rtype(), started: string | null = null) => validate(s, t, cfg, now, started).map((i) => i.field);
const worker = { key: "a", userId: 2, name: "علی", hours: "0", minutes: "30" };

describe("failure form logic", () => {
  it("asks for an outcome, then only what the situation needs", () => {
    expect(fields(at())).toEqual(["outcome"]);
    expect(fields(at({ outcome: "STOPPED" }))).toEqual(["stop", "end", "causes", "labor"]); // opening a stop with work
    expect(fields(at({ outcome: "STOPPED", noticeOnly: true }))).toEqual(["causes"]); // only announcing it
    expect(fields(at({ outcome: "STOPPED", expectedEpisodeId: 70 }))).toEqual(["end", "labor"]); // work session, still stopped
    expect(fields(at({ outcome: "RESTORED", expectedEpisodeId: 70 }))).toEqual(["end", "actions", "labor"]);
    expect(fields(at({ outcome: "RESTORED" }))).toEqual(["stop", "end", "causes", "actions", "labor"]); // fixed on the spot
  });

  it("checks the session: end after start, minutes within it, not before the stop began", () => {
    const base = { outcome: "RESTORED" as const, expectedEpisodeId: 70, actions: [{ itemId: 1, text: "" }], labor: [worker] };
    expect(fields(at({ ...base, endTimeText: "09:00" }))).toEqual(["end"]);
    expect(fields(at({ ...base, endTimeText: "10:20" }))).toEqual(["labor"]); // 30 minutes in a 20-minute session
    expect(fields(at({ ...base, endTimeText: "11:00" }))).toEqual([]);
    expect(fields(at({ ...base, endTimeText: "11:00" }), rtype(), "2026-03-19T00:00:00Z")).toEqual(["datetime"]);
  });

  it("a notice sends no end and no labor; the flag counts only while the report opens a stop", () => {
    const s = at({ outcome: "STOPPED", noticeOnly: true, endTimeText: "11:00", labor: [worker], causes: [{ itemId: 5, text: "" }] });
    const body = buildCreateBody(s, rtype(), null);
    expect(body).toMatchObject({ stop_notice_only: true, participants: [] });
    expect(body).not.toHaveProperty("ended_at");
    const back = fromDraftPayload(toDraftPayload(s), { equipment: equip, names: {} });
    expect(back).toMatchObject({ noticeOnly: true, endTimeText: "11:00" }); // hidden input is kept for unticking
    const session = buildCreateBody({ ...s, expectedEpisodeId: 70 }, rtype(), null);
    expect(session).not.toHaveProperty("stop_notice_only");
    expect(session.participants).toHaveLength(1);
    expect(session.ended_at).toBeDefined();
  });

  it("sends only the chips the situation takes, in order, with the state the author saw", () => {
    const s = at({ outcome: "RESTORED", expectedEpisodeId: 70, endTimeText: "11:00", labor: [worker],
      causes: [{ itemId: 5, text: "" }], actions: [{ itemId: null, text: "روانکاری" }, { itemId: 1, text: "" }] });
    const body = buildCreateBody(s, rtype(), null);
    expect(body).toMatchObject({ failure_outcome: "RESTORED", expected_episode_id: 70, restore_actions: [{ other_text: "روانکاری" }, { item_id: 1 }] });
    expect(body).not.toHaveProperty("failure_causes");
    expect(body.ended_at).toBeDefined();
    expect(buildCreateBody(s, monitoring, null)).not.toHaveProperty("failure_outcome"); // hidden data is never sent
  });

  it("a restore sends causes only when the author changed them; a draft keeps the change", () => {
    const s = at({ outcome: "RESTORED", expectedEpisodeId: 70, endTimeText: "11:00", labor: [worker], actions: [{ itemId: 1, text: "" }],
      causes: [{ itemId: 6, text: "" }], expectedCauses: [{ itemId: 5, text: "" }] });
    const changed = { failure_causes: [{ item_id: 6 }], expected_failure_causes: [{ item_id: 5 }] };
    expect(buildCreateBody(s, rtype(), null)).toMatchObject(changed);
    expect(buildCreateBody({ ...s, expectedCauses: null }, rtype(), null)).not.toHaveProperty("failure_causes");
    expect(buildCreateBody({ ...s, outcome: "STOPPED" }, rtype(), null)).not.toHaveProperty("expected_failure_causes");
    expect(fields({ ...s, causes: [] })).toEqual(["causes"]);
    const back = fromDraftPayload(toDraftPayload(s), { equipment: equip, names: {} });
    expect(back).toMatchObject({ causes: s.causes, expectedCauses: s.expectedCauses });
  });

  it("reads chips back from the server's shape, where the unused key is null", () => {
    expect(fromDraftPayload({ expected_episode_id: 70, restore_actions: [{ item_id: 1 }] }, { equipment: equip, names: {} }).actions).toEqual([]);
    const back = fromDraftPayload({ failure_outcome: "STOPPED", failure_causes: [{ item_id: null, other_text: "کابل" }, { item_id: 5, other_text: null }] } as never, { equipment: equip, names: {} });
    expect(back.causes).toEqual([{ itemId: null, text: "کابل" }, { itemId: 5, text: "" }]);
  });

  it("a draft keeps every new field; a date-only report never shows its placeholder time", () => {
    const s = at({ outcome: "STOPPED", expectedEpisodeId: 70, endTimeText: "11:00", causes: [{ itemId: 5, text: "" }, { itemId: null, text: "کابل" }] });
    const back = fromDraftPayload(toDraftPayload(s), { equipment: equip, names: {} });
    expect(back).toMatchObject({ outcome: "STOPPED", expectedEpisodeId: 70, endTimeText: "11:00", causes: s.causes });
    const dateOnly = at({ typeId: 2, timeText: "", timeUnknown: true, labor: [worker] });
    expect(fields(dateOnly, monitoring)).toEqual([]);
    expect(buildCreateBody(dateOnly, monitoring, null)).toMatchObject({ time_unknown: true });
    expect(fromDraftPayload(toDraftPayload(dateOnly), { equipment: equip, names: {} })).toMatchObject({ timeUnknown: true, timeText: "" });
  });
});

function routes(over: Record<string, () => Response> = {}, o: { drafts?: Draft[] } = {}) {
  return mockFetch({
    "POST /auth/refresh": () => json(200, tokenBody(ali)),
    "GET /reports/entry-config": () => json(200, cfg),
    "GET /report-types": () => json(200, [rtype(), monitoring]),
    "GET /reports/drafts": () => json(200, o.drafts ?? []),
    "GET /reports/equipment-quick-pick": () => json(200, { recent: [], frequent: [] }),
    "GET /equipment": () => json(200, { items: [equip], total: 1, limit: 20, offset: 0 }),
    "GET /equipment/9": () => json(200, equip),
    "GET /reports/participant-candidates": () => json(200, [{ id: 2, full_name: "علی رضایی" }]),
    "GET /reports/failure-state": () => json(200, { equipment_id: 9, open_episode: null }),
    "GET /failure-types": () => json(200, [item(5, "خرابی قطعه"), item(6, "خارج شدن از تنظیم")]),
    "GET /restore-actions": () => json(200, [item(1, "تعویض قطعه")]),
    "GET /failure-summary/equipment/9": () => json(200, { equipment: { id: 9, code: "ELV-001" }, state: "OK", open_episode: null, recent_closed: [] }),
    "POST /reports/heartbeat": () => json(200, { ok: true, server_time: ts }),
    "POST /reports/drafts": () => json(201, { id: 1, payload: {}, version: 1, created_at: ts, updated_at: ts }),
    ...over,
  } as Parameters<typeof mockFetch>[0]);
}
async function startFailure() {
  await userEvent.click(await screen.findByRole("radio", { name: /خرابی/ }));
  await userEvent.click(await screen.findByRole("combobox", { name: /^تجهیز/ }));
  await userEvent.click(await screen.findByRole("option", { name: /ELV-001/ }));
}
const submit = () => userEvent.click(screen.getByRole("button", { name: "ثبت گزارش" }));
const created = (m: ReturnType<typeof mockFetch>) => m.calls.filter((c) => c.method === "POST" && c.path === "/reports");

describe("failure form page", () => {
  it("a notice-only stop: main cause can be changed, nothing about labor is asked, the chips go in order", async () => {
    const m = routes({ "POST /reports": () => json(201, { id: 1, report_number: "05-ELV-001", created_at: ts }) });
    renderApp("/reports/new");
    await startFailure();
    await userEvent.click(await screen.findByRole("radio", { name: "شروع توقف جدید" }));
    expect(await screen.findByRole("group", { name: "ردیف 1" })).toBeInTheDocument(); // opening with work: end and labor
    await userEvent.click(screen.getByRole("checkbox", { name: "فقط اعلام توقف" }));
    expect(screen.queryByRole("group", { name: "پایان کار" })).not.toBeInTheDocument();
    const causes = await screen.findByRole("group", { name: "عامل خرابی" });
    await userEvent.click(await within(causes).findByRole("button", { name: "+ خرابی قطعه" }));
    await userEvent.click(within(causes).getByRole("button", { name: "+ خارج شدن از تنظیم" }));
    await userEvent.click(within(causes).getByRole("button", { name: "خارج شدن از تنظیم" })); // make it the main one
    expect(within(causes).getByRole("button", { name: "عامل اصلی: خارج شدن از تنظیم" })).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: "اقدام رفع خرابی" })).not.toBeInTheDocument();
    expect(screen.queryByRole("group", { name: "ردیف 1" })).not.toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("شرح گزارش"), "توقف");
    await submit();
    await waitFor(() => expect(created(m)).toHaveLength(1));
    expect(created(m)[0].body).toMatchObject({ stop_notice_only: true, participants: [], failure_outcome: "STOPPED", expected_episode_id: null, failure_causes: [{ item_id: 6 }, { item_id: 5 }] });
  });

  it("changing the choice warns, and restoring on the spot asks for labor", async () => {
    routes();
    renderApp("/reports/new");
    await startFailure();
    await userEvent.click(await screen.findByRole("radio", { name: "شروع توقف جدید" }));
    expect(screen.queryByText(/انتخاب را برگردانید/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("radio", { name: "رفع خرابی در همین گزارش" }));
    expect(screen.getByText(/اگر تجهیز هنوز متوقف است/)).toBeInTheDocument();
    expect(await screen.findByRole("group", { name: "ردیف 1" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("radio", { name: "شروع توقف جدید" }));
    expect(screen.getByRole("group", { name: "ردیف 1" })).toBeInTheDocument(); // rows on screen are never hidden silently
  });

  it("a failed list load offers a retry and never calls a chosen item invalid", async () => {
    let fail = true;
    routes({ "GET /failure-types": () => (fail ? json(500, { detail: "x" }) : json(200, [item(5, "خرابی قطعه")])) },
      { drafts: [{ id: 1, version: 1, created_at: ts, updated_at: ts,
        payload: { report_type_id: 1, equipment_id: 9, description: "ادامه", failure_outcome: "STOPPED", expected_episode_id: null, failure_causes: [{ item_id: 5, other_text: null }] } }] });
    renderApp("/reports/new");
    const retry = await screen.findByRole("button", { name: "دریافت دوبارهٔ فهرست‌ها" });
    expect(screen.queryByText(/مورد نامعتبر/)).not.toBeInTheDocument();
    fail = false;
    await userEvent.click(retry);
    expect(await screen.findByRole("button", { name: "عامل اصلی: خرابی قطعه" })).toBeInTheDocument();
  });

  it("a stale state (409) re-reads the equipment and asks for the choice again", async () => {
    let stopped = false;
    const m = routes({
      "GET /reports/failure-state": () => json(200, { equipment_id: 9, open_episode: stopped ? openStop : null }),
      "POST /reports": () => { stopped = true; return json(409, { detail: { code: "failure_state_changed", open_episode_id: 70 } }); },
    });
    renderApp("/reports/new");
    await startFailure();
    await userEvent.click(await screen.findByRole("radio", { name: "شروع توقف جدید" }));
    await userEvent.click(screen.getByRole("checkbox", { name: "فقط اعلام توقف" }));
    await userEvent.click(await screen.findByRole("button", { name: "+ خرابی قطعه" }));
    await userEvent.type(screen.getByLabelText("شرح گزارش"), "توقف");
    await submit();
    expect(await screen.findByText(/وضعیت توقف این تجهیز تغییر کرده است/)).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "رفع خرابی و راه‌اندازی تجهیز" })).not.toBeChecked();
    expect(screen.getByText(/عامل و اقدام انتخاب‌شده پاک شد/)).toBeInTheDocument();
    expect(screen.getByText(/متوقف است\./)).toBeInTheDocument();
    await submit();
    expect(await screen.findByText("وضعیت تجهیز بعد از این کار را انتخاب کنید.")).toBeInTheDocument();
    expect(created(m)).toHaveLength(1);
  });

  it("chips chosen for one stop are not carried to the stop that replaced it", async () => {
    routes({ "GET /reports/failure-state": () => json(200, { equipment_id: 9, open_episode: { ...openStop, id: 71 } }) },
      { drafts: [{ id: 1, version: 1, created_at: ts, updated_at: ts,
        payload: { report_type_id: 1, equipment_id: 9, description: "ادامه", failure_outcome: "RESTORED", expected_episode_id: 70, restore_actions: [{ item_id: 1, other_text: null }] } }] });
    renderApp("/reports/new");
    await userEvent.click(await screen.findByRole("radio", { name: "رفع خرابی و راه‌اندازی تجهیز" }));
    const actions = await screen.findByRole("group", { name: "اقدام رفع خرابی" });
    expect(await within(actions).findByRole("button", { name: "+ تعویض قطعه" })).toBeInTheDocument(); // offered again, not selected
  });

  it("a restore shows the stop's cause and records a change with what was seen", async () => {
    const stop = { ...openStop, causes: [{ item_id: 5, name: "خرابی قطعه", text: null }] };
    routes({ "GET /reports/failure-state": () => json(200, { equipment_id: 9, open_episode: stop }) });
    renderApp("/reports/new");
    await startFailure();
    await userEvent.click(await screen.findByRole("radio", { name: "رفع خرابی و راه‌اندازی تجهیز" }));
    const causes = await screen.findByRole("group", { name: "عامل خرابی" });
    expect(within(causes).getByRole("button", { name: "عامل اصلی: خرابی قطعه" })).toBeInTheDocument();
  });

  it("a restore whose cause was changed and then put back sends no cause change", async () => {
    const stop = { ...openStop, causes: [{ item_id: 5, name: "خرابی قطعه", text: null }] };
    const payload = toDraftPayload(at({ outcome: "RESTORED", expectedEpisodeId: openStop.id, endTimeText: "11:00", labor: [worker],
      actions: [{ itemId: 1, text: "" }], description: "رفع" }));
    const m = routes({ "GET /reports/failure-state": () => json(200, { equipment_id: 9, open_episode: stop }),
      "POST /reports": () => json(201, { id: 1, report_number: "05-ELV-001", created_at: ts }) },
      { drafts: [{ id: 1, version: 1, created_at: ts, updated_at: ts, payload }] });
    renderApp("/reports/new");
    const causes = await screen.findByRole("group", { name: "عامل خرابی" });
    await userEvent.type(within(causes).getByRole("textbox", { name: "سایر عامل خرابی" }), "رولر{Enter}");
    fireEvent.keyUp(within(causes).getByRole("button", { name: "رولر" }), { key: "Delete" });
    await waitFor(() => expect(within(causes).queryByRole("button", { name: "رولر" })).not.toBeInTheDocument());
    await submit();
    await waitFor(() => expect(created(m)).toHaveLength(1));
    expect(created(m)[0].body).toMatchObject({ failure_outcome: "RESTORED", expected_episode_id: openStop.id });
    expect(created(m)[0].body).not.toHaveProperty("failure_causes");
    expect(created(m)[0].body).not.toHaveProperty("expected_failure_causes");
  });

  it("going back to what the stop had counts as untouched, order included", () => {
    const seen = [{ itemId: 5, text: "" }, { itemId: null, text: "رولر" }];
    expect(causeEdit([{ itemId: 5, text: "" }, { itemId: null, text: " رولر " }], seen)).toEqual({ causes: [], expectedCauses: null });
    expect(causeEdit([...seen].reverse(), seen).expectedCauses).toBe(seen); // another main cause is a change
  });

  it("a failed re-read after a 409 leaves no old state to submit against", async () => {
    let posted = false;
    const m = routes({
      "GET /reports/failure-state": () => (posted ? json(500, { detail: "x" }) : json(200, { equipment_id: 9, open_episode: openStop })),
      "POST /reports": () => { posted = true; return json(409, { detail: { code: "failure_state_changed", open_episode_id: 71 } }); },
    });
    renderApp("/reports/new");
    await startFailure();
    await userEvent.click(await screen.findByRole("radio", { name: /ادامه کار روی خرابی موجود/ }));
    await userEvent.type(screen.getByLabelText("شرح گزارش"), "کار");
    await userEvent.clear(screen.getByLabelText("تاریخ رویداد (شمسی)"));
    await userEvent.type(screen.getByLabelText("تاریخ رویداد (شمسی)"), "1404/12/27");
    await userEvent.clear(screen.getByLabelText("ساعت رویداد"));
    await userEvent.type(screen.getByLabelText("ساعت رویداد"), "12:00");
    await userEvent.type(screen.getByLabelText("ساعت پایان کار"), "13:00");
    await submit();
    expect(await screen.findByRole("button", { name: "تلاش دوباره" })).toBeInTheDocument();
    await submit();
    expect(await screen.findByText(/هنوز از سرور دریافت نشده است/)).toBeInTheDocument();
    expect(created(m)).toHaveLength(1);
  });

  it("a restored draft whose stop was closed meanwhile does not keep its old choice", async () => {
    routes({}, { drafts: [{ id: 1, version: 1, created_at: ts, updated_at: ts,
      payload: { report_type_id: 1, equipment_id: 9, description: "ادامه", failure_outcome: "RESTORED", expected_episode_id: 70 } }] });
    renderApp("/reports/new");
    expect(await screen.findByRole("radio", { name: "رفع خرابی در همین گزارش" })).not.toBeChecked();
    expect(screen.getByText(/وضعیت توقف این تجهیز تغییر کرده است/)).toBeInTheDocument();
  });
});

const stoppedSummary = {
  equipment: { id: 9, code: "ELV-001" }, state: "STOPPED", recent_closed: [],
  open_episode: {
    id: 70, group: { id: 1, code: "ELV", name: "آسانسور" }, is_open: true, started_at: openStop.started_at, downtime_minutes: 0, operating_day_minutes: 960, downtime_so_far_minutes: 90, causes: [],
    reports: [
      { id: 1, report_number: "05-ELV-001", episode_role: "OPEN", event_datetime: openStop.started_at, time_unknown: false, creator: { id: 3, full_name: "حسن" }, description_summary: "صدای غیرعادی" },
      { id: 2, report_number: "05-ELV-002", episode_role: "SESSION", event_datetime: openStop.started_at, time_unknown: false, creator: { id: 3, full_name: "حسن" }, description_summary: "کار اول" },
    ],
  },
};
const stopped = {
  "GET /failure-summary/equipment/9": () => json(200, stoppedSummary),
  "GET /reports/failure-state": () => json(200, { equipment_id: 9, open_episode: openStop }),
};

describe("around a running stop", () => {
  it("another kind of report shows the stop and offers a failure report, keeping what was typed", async () => {
    routes(stopped);
    renderApp("/reports/new");
    await userEvent.click(await screen.findByRole("radio", { name: /پایش/ }));
    await userEvent.click(await screen.findByRole("combobox", { name: /^تجهیز/ }));
    await userEvent.click(await screen.findByRole("option", { name: /ELV-001/ }));
    expect(await screen.findByText(/صدای غیرعادی/)).toBeInTheDocument();
    expect(screen.getByText(/کار اول/)).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("شرح گزارش"), "دیدم");
    await userEvent.click(screen.getByRole("button", { name: "تغییر به گزارش خرابی" }));
    expect(await screen.findByRole("radio", { name: "رفع خرابی و راه‌اندازی تجهیز" })).toBeInTheDocument();
    expect(screen.getByLabelText("شرح گزارش")).toHaveValue("دیدم");
    expect(screen.queryByRole("button", { name: "تغییر به گزارش خرابی" })).not.toBeInTheDocument();
  });

  it("a material request is told that it joins the stop", async () => {
    const material = rtype({ id: 3, code: "MATERIAL_REQUEST", name_fa: "درخواست متریال", kind: "MATERIAL_REQUEST", is_failure: false, labor_mode: "NONE", equipment_mode: "OPTIONAL", followup_mode: "REQUIRED" });
    routes({ ...stopped, "GET /report-types": () => json(200, [rtype(), material]) });
    renderApp("/reports/new");
    await userEvent.click(await screen.findByRole("radio", { name: /درخواست متریال/ }));
    await userEvent.click(await screen.findByRole("button", { name: "افزودن تجهیز - اختیاری" }));
    await userEvent.click(await screen.findByRole("combobox", { name: /^تجهیز/ }));
    await userEvent.click(await screen.findByRole("option", { name: /ELV-001/ }));
    expect(await screen.findByText(/به همین توقف وصل می‌شود/)).toBeInTheDocument();
    expect(screen.queryByText(/به توقف وصل نمی‌شود/)).not.toBeInTheDocument();
  });

  it("opened from a stop, a blank form is a failure report for that equipment", async () => {
    routes(stopped);
    renderApp("/reports/new?stopped_equipment=9");
    expect(await screen.findByRole("radio", { name: "رفع خرابی و راه‌اندازی تجهیز" })).toBeInTheDocument();
    expect(screen.queryByText(/گزارش نیمه‌تمام/)).not.toBeInTheDocument();
  });

  it("the equipment of a form opened from a stop is locked until the author leaves through the menu", async () => {
    routes(stopped);
    renderApp("/reports/new?stopped_equipment=9");
    const box = await screen.findByRole("combobox", { name: /^تجهیز/ });
    expect(box).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "تغییر نوع" }));
    await userEvent.click(screen.getByRole("radio", { name: /پایش/ }));
    expect(screen.getByRole("combobox", { name: /^تجهیز/ })).toBeDisabled(); // changing the kind keeps it
    await userEvent.click(screen.getAllByRole("link", { name: "ثبت گزارش" })[0]);
    await waitFor(() => expect(screen.getByRole("combobox", { name: /^تجهیز/ })).toBeEnabled());
  });

  it("a restored draft of the same stop is locked too", async () => {
    routes(stopped, { drafts: [{ id: 1, version: 1, created_at: ts, updated_at: ts, payload: { report_type_id: 1, equipment_id: 9, description: "ادامه" } }] });
    renderApp("/reports/new?stopped_equipment=9");
    await waitFor(async () => expect(await screen.findByRole("combobox", { name: /^تجهیز/ })).toBeDisabled());
    expect(screen.queryByText(/گزارش نیمه‌تمام دارید/)).not.toBeInTheDocument();
  });

  const unfinished: Draft = { id: 1, version: 1, created_at: ts, updated_at: ts, payload: { report_type_id: 2, description: "کار دیروز" } };

  it("never overwrites an unfinished report silently: keeping it leaves it as it was", async () => {
    const m = routes(stopped, { drafts: [unfinished] });
    renderApp("/reports/new?stopped_equipment=9");
    await userEvent.click(await screen.findByRole("button", { name: "ادامهٔ گزارش نیمه‌تمام" }));
    expect(screen.getByLabelText("شرح گزارش")).toHaveValue("کار دیروز");
    expect(screen.queryByText(/گزارش نیمه‌تمام دارید/)).not.toBeInTheDocument();
    expect(m.calls.some((c) => c.method === "DELETE")).toBe(false);
  });

  it("discarding it with the usual button then opens the failure report", async () => {
    let drafts: Draft[] = [unfinished];
    routes({ ...stopped, "GET /reports/drafts": () => json(200, drafts), "DELETE /reports/drafts/1": () => { drafts = []; return json(200, { ok: true }); } });
    renderApp("/reports/new?stopped_equipment=9");
    expect(await screen.findByText(/گزارش توقف باز نشد/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "دورانداختن پیش‌نویس" }));
    expect(await screen.findByRole("radio", { name: "رفع خرابی و راه‌اندازی تجهیز" })).toBeInTheDocument();
    expect(screen.getByLabelText("شرح گزارش")).toHaveValue("");
  });

  it("text typed while the equipment is still loading is never replaced", async () => {
    let answer: (r: Response) => void = () => undefined;
    routes({ ...stopped, "GET /equipment/9": (() => new Promise<Response>((r) => { answer = r; })) as never });
    renderApp("/reports/new?stopped_equipment=9");
    await userEvent.click(await screen.findByRole("radio", { name: /پایش/ }));
    await userEvent.type(screen.getByLabelText("شرح گزارش"), "تازه");
    answer(json(200, equip));
    expect(await screen.findByText(/گزارش نیمه‌تمام دارید/)).toBeInTheDocument();
    expect(screen.getByLabelText("شرح گزارش")).toHaveValue("تازه");
  });

  it("a failed delete keeps the form, says so, and does not undo a conflict halt raised meanwhile", async () => {
    let answerSave: (r: Response) => void = () => undefined;
    const m = routes({ "PUT /reports/drafts/1": (() => new Promise<Response>((r) => { answerSave = r; })) as never,
      "DELETE /reports/drafts/1": () => json(500, { detail: "x" }) }, { drafts: [unfinished] });
    renderApp("/reports/new");
    await userEvent.type(await screen.findByLabelText("شرح گزارش"), " و امروز");
    await userEvent.click(screen.getByRole("button", { name: "ذخیرهٔ پیش‌نویس" }));
    await userEvent.click(screen.getByRole("button", { name: "دورانداختن پیش‌نویس" }));
    answerSave(json(409, { detail: "draft_version_conflict" }));
    expect(await screen.findByText(/دورانداختن پیش‌نویس انجام نشد/)).toBeInTheDocument();
    expect(screen.getByLabelText("شرح گزارش")).toHaveValue("کار دیروز و امروز");
    const saves = m.count("PUT /reports/drafts/1");
    Object.defineProperty(document, "visibilityState", { configurable: true, value: "hidden" });
    document.dispatchEvent(new Event("visibilitychange"));
    Object.defineProperty(document, "visibilityState", { configurable: true, value: "visible" });
    await new Promise((r) => setTimeout(r, 50)); // a save would be sent on the next ticks
    expect(m.count("PUT /reports/drafts/1")).toBe(saves);
  });

  it("a lookup that returns after the report was filed raises no question on the next form", async () => {
    let answer: (r: Response) => void = () => undefined;
    routes({ "GET /equipment/9": (() => new Promise<Response>((r) => { answer = r; })) as never,
      "POST /reports": () => json(201, { id: 1, report_number: "05-ELV-001", created_at: ts }) });
    renderApp("/reports/new?stopped_equipment=9");
    await userEvent.click(await screen.findByRole("radio", { name: /پایش/ }));
    await userEvent.click(await screen.findByRole("combobox", { name: /^تجهیز/ }));
    await userEvent.click(await screen.findByRole("option", { name: /ELV-001/ }));
    await userEvent.type(screen.getByLabelText("شرح گزارش"), "بازدید");
    await submit();
    expect(await screen.findByText(/گزارش ثبت شد/)).toBeInTheDocument();
    answer(json(200, equip));
    await userEvent.click(screen.getByRole("button", { name: "ثبت گزارش جدید" }));
    expect(screen.queryByText(/گزارش نیمه‌تمام دارید/)).not.toBeInTheDocument();
  });

  it("leaving the stop request through the menu removes the question", async () => {
    routes(stopped, { drafts: [unfinished] });
    renderApp("/reports/new?stopped_equipment=9");
    expect(await screen.findByText(/گزارش نیمه‌تمام دارید/)).toBeInTheDocument();
    await userEvent.click(screen.getAllByRole("link", { name: "ثبت گزارش" })[0]);
    await waitFor(() => expect(screen.queryByText(/گزارش نیمه‌تمام دارید/)).not.toBeInTheDocument());
    expect(screen.getByLabelText("شرح گزارش")).toHaveValue("کار دیروز");
  });

  it("a short restore on the spot suggests Monitoring, without blocking", async () => {
    routes();
    renderApp("/reports/new");
    await startFailure();
    await userEvent.click(await screen.findByRole("radio", { name: "رفع خرابی در همین گزارش" }));
    const set = async (label: string, value: string) => { await userEvent.clear(screen.getByLabelText(label)); await userEvent.type(screen.getByLabelText(label), value); };
    await set("تاریخ رویداد (شمسی)", "1404/12/27");
    await set("ساعت رویداد", "12:00");
    await set("ساعت پایان کار", "12:20");
    expect(screen.queryByText(/مناسب‌تر است/)).not.toBeInTheDocument(); // the threshold itself is not "shorter"
    await set("ساعت پایان کار", "12:19");
    expect(screen.getByText(/مناسب‌تر است/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "تغییر به پایش" }));
    expect(screen.queryByRole("radio", { name: "رفع خرابی در همین گزارش" })).not.toBeInTheDocument();
  });
});
