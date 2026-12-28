import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { json, makeUser, mockFetch, renderApp, resetClientState, tokenBody } from "../../test/utils";
import type { EntryConfig, ReportType } from "../../api/types";
import { durationText, failureText } from "../../lib/episodes";
import { textsFromDate } from "../../lib/jalali";
import { buildCreateBody, earlierStopStart, emptyState, fromDraftPayload, toDraftPayload, validate, EMPTY_STOP, type FormState, type StopStart } from "./reportForm";

beforeEach(() => resetClientState());
afterEach(() => resetClientState());

const ts = "2026-03-20T20:30:00";
const cfg: EntryConfig = {
  favorites_only: false, max_favorite_people: 25, default_labor_minutes: 30, max_participant_minutes: 1440, max_participants: 30,
  max_description_length: 5000, future_tolerance_minutes: 5, failure_advisory_minutes: 20, groups: [{ id: 1, code: "ELV", name: "آسانسور" }],
};
const failure: ReportType = { id: 1, code: "FAILURE", name_fa: "خرابی", is_failure: true, labor_mode: "OPTIONAL", equipment_mode: "REQUIRED", help_fa: null, is_system: true, kind: "FAILURE", followup_mode: "NONE", is_active: true, created_at: ts, updated_at: ts };
const equip = { id: 9, equipment_code: "ELV-001", group_id: 1, group_code: "ELV", group_name: "آسانسور", description: null, is_active: true, created_at: ts, updated_at: ts };
const ali = makeUser({ id: 2, username: "ali", full_name: "علی رضایی", role_code: "USER", role_label_fa: "کاربر", group_ids: [1] });

const stop = (o: Partial<StopStart>): StopStart => ({ ...EMPTY_STOP, timing: "EARLIER", ...o });
const at = (o: Partial<FormState> = {}): FormState => ({
  ...emptyState(), typeId: 1, equipment: equip, dateText: "1404/12/27", timeText: "10:00", endTimeText: "11:00", description: "x",
  outcome: "STOPPED", causes: [{ itemId: 5, text: "" }], labor: [{ key: "a", userId: 2, name: "علی", hours: "0", minutes: "30" }], ...o,
});
const now = new Date("2026-03-25T00:00:00Z");
const fields = (s: FormState) => validate(s, failure, cfg, now).map((i) => i.field);
const workStart = () => new Date(buildCreateBody(at(), failure, null).event_datetime);
const hoursBefore = (s: FormState) => (workStart().getTime() - earlierStopStart(s)!.getTime()) / 3_600_000;

describe("stop start", () => {
  it("has no preselected answer and requires one", () => {
    expect(emptyState().stop?.timing).toBe("");
    expect(fields(at())).toEqual(["stop"]);
    expect(fields(at({ stop: stop({ timing: "SAME" }) }))).toEqual([]);
    expect(buildCreateBody(at({ stop: stop({ timing: "SAME", hours: "2" }) }), failure, null)).not.toHaveProperty("stop_started_at");
  });

  it("counts «before» from the work start, or takes a date and time before it", () => {
    expect(hoursBefore(at({ stop: stop({ hours: "۲", minutes: "30" }) }))).toBe(2.5);
    expect(hoursBefore(at({ stop: stop({ entry: "AT", timeText: "07:00" }) }))).toBe(3); // empty date = the work day
    expect(fields(at({ stop: stop({}) }))).toEqual(["stop"]);
    expect(fields(at({ stop: stop({ entry: "AT", timeText: "10:00" }) }))).toEqual(["stop"]); // not before the work
  });

  it("is sent only by a report that opens a stop with work, and survives a draft", () => {
    const s = at({ stop: stop({ hours: "2" }) });
    expect(buildCreateBody(s, failure, null).stop_started_at).toBeDefined();
    expect(buildCreateBody({ ...s, noticeOnly: true }, failure, null)).not.toHaveProperty("stop_started_at");
    expect(buildCreateBody({ ...s, expectedEpisodeId: 70 }, failure, null)).not.toHaveProperty("stop_started_at");
    expect(fromDraftPayload(toDraftPayload(s), { equipment: equip, names: {} }).stop).toEqual(s.stop);
    expect(fromDraftPayload({}, { equipment: equip, names: {} }).stop).toEqual(EMPTY_STOP);
  });

  it("asks before filing a stop that began more than 24 hours before the work", async () => {
    const m = mockFetch({
      "POST /auth/refresh": () => json(200, tokenBody(ali)),
      "GET /reports/entry-config": () => json(200, cfg),
      "GET /report-types": () => json(200, [failure]),
      "GET /reports/drafts": () => json(200, []),
      "GET /reports/equipment-quick-pick": () => json(200, { recent: [], frequent: [] }),
      "GET /equipment": () => json(200, { items: [equip], total: 1, limit: 20, offset: 0 }),
      "GET /reports/participant-candidates": () => json(200, [{ id: 2, full_name: "علی رضایی" }]),
      "GET /reports/failure-state": () => json(200, { equipment_id: 9, open_episode: null }),
      "GET /failure-types": () => json(200, [{ id: 5, name: "خرابی قطعه", group_id: null, is_active: true }]),
      "GET /restore-actions": () => json(200, []),
      "GET /failure-summary/equipment/9": () => json(200, { equipment: { id: 9, code: "ELV-001" }, state: "OK", open_episode: null, recent_closed: [] }),
      "POST /reports/drafts": () => json(201, { id: 1, payload: {}, version: 1, created_at: ts, updated_at: ts }),
      "POST /reports": () => json(201, { id: 1, report_number: "05-ELV-001", created_at: ts }),
    } as Parameters<typeof mockFetch>[0]);
    renderApp("/reports/new");
    await userEvent.click(await screen.findByRole("radio", { name: /خرابی/ }));
    await userEvent.click(await screen.findByRole("combobox", { name: /^تجهیز/ }));
    await userEvent.click(await screen.findByRole("option", { name: /ELV-001/ }));
    await userEvent.click(await screen.findByRole("radio", { name: "تجهیز متوقف است" }));
    expect(screen.getByRole("radio", { name: "هم‌زمان با شروع این کار" })).not.toBeChecked();
    expect(screen.getByRole("radio", { name: "پیش از شروع این کار" })).not.toBeChecked();
    await userEvent.click(screen.getByRole("radio", { name: "پیش از شروع این کار" }));
    await userEvent.type(screen.getByLabelText("ساعت قبل‌تر"), "30");
    const ago = textsFromDate(new Date(Date.now() - 3_600_000));
    await userEvent.clear(screen.getByLabelText("تاریخ رویداد (شمسی)"));
    await userEvent.type(screen.getByLabelText("تاریخ رویداد (شمسی)"), ago.dateText);
    await userEvent.clear(screen.getByLabelText("ساعت رویداد"));
    await userEvent.type(screen.getByLabelText("ساعت رویداد"), ago.timeText);
    const end = textsFromDate(new Date());
    await userEvent.type(screen.getByLabelText("تاریخ پایان کار"), end.dateText);
    await userEvent.type(screen.getByLabelText("ساعت پایان کار"), end.timeText);
    await userEvent.click(await screen.findByRole("button", { name: "+ خرابی قطعه" }));
    await userEvent.type(screen.getByLabelText("شرح گزارش"), "توقف");
    const sent = () => m.calls.filter((c) => c.method === "POST" && c.path === "/reports");
    await userEvent.click(screen.getByRole("button", { name: "ثبت گزارش" }));
    expect(await screen.findByText(/اصلاح آن فقط با مدیر است/)).toBeInTheDocument();
    expect(sent()).toHaveLength(0);
    await userEvent.click(screen.getByRole("button", { name: "تأیید" }));
    await waitFor(() => expect(sent()).toHaveLength(1));
    expect(sent()[0].body).toHaveProperty("stop_started_at");
  });
});

describe("durations", () => {
  it("shows whole hours rounded down, in days of the given length", () => {
    expect(durationText(59, 960)).toBe("کمتر از یک ساعت");
    expect(durationText(119, 960)).toBe("۱ ساعت");
    expect(durationText(18 * 60, 960)).toBe("۱ روز و ۲ ساعت");
    expect(durationText(28 * 60, 1440)).toBe("۱ روز و ۴ ساعت");
    expect(failureText({ started_at: "2026-03-20T08:00:00Z", ended_at: "2026-03-21T08:59:00Z" })).toBe("۱ روز");
    expect(failureText({ started_at: "2026-03-20T08:00:00Z", ended_at: null }, new Date("2026-03-20T09:05:00Z"))).toBe("تا اکنون ۱ ساعت");
  });
});
