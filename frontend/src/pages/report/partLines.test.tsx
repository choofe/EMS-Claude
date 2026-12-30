import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { json, makeUser, mockFetch, renderApp, resetClientState, tokenBody } from "../../test/utils";
import type { EntryConfig, ReportDetail, ReportType } from "../../api/types";
import { parseQuantity } from "../../lib/parts";
import { loadLocal, makeSnapshot, saveLocal } from "../../lib/localDraft";
import { takePart } from "./PartLinesSection";
import { reportText } from "../reports/reportText";
import { buildCreateBody, emptyState, fromDraftPayload, hiddenByTypeChange, isBlank, toDraftPayload, validate, type FormState, type PartRow } from "./reportForm";

beforeEach(() => resetClientState());
afterEach(() => resetClientState());

const ts = "2026-03-20T20:30:00";
const cfg: EntryConfig = {
  favorites_only: false, max_favorite_people: 25, default_labor_minutes: 30, max_participant_minutes: 1440, max_participants: 30,
  max_description_length: 5000, future_tolerance_minutes: 5, failure_advisory_minutes: 20, groups: [{ id: 1, code: "ELV", name: "آسانسور" }],
};
const rtype = (id: number, kind: string, o: Partial<ReportType> = {}): ReportType => ({
  id, code: kind, name_fa: kind === "MATERIAL_REQUEST" ? "درخواست متریال" : kind, is_failure: false, labor_mode: "NONE", equipment_mode: "OPTIONAL",
  help_fa: null, is_system: true, kind, followup_mode: "REQUIRED", is_active: true, created_at: ts, updated_at: ts, ...o });
const request = rtype(3, "MATERIAL_REQUEST");
const monitoring = rtype(2, "MONITORING", { labor_mode: "OPTIONAL", followup_mode: "NONE" });
const failure = rtype(1, "FAILURE", { equipment_mode: "REQUIRED", labor_mode: "OPTIONAL", followup_mode: "NONE" });
const row = (o: Partial<PartRow> = {}): PartRow => ({ key: "k", isOther: true, partId: null, other: "سیم", unitId: 4, quantity: "۲٫۵", note: "", ...o });
const at = (o: Partial<FormState> = {}): FormState => ({ ...emptyState(), typeId: 3, groupId: 1, description: "x", ...o });
const fields = (s: FormState, t: ReportType) => validate(s, t, cfg).map((i) => i.field);

describe("part lines logic", () => {
  it("reads quantities as typed and refuses the rest", () => {
    expect(["۲٫۵", " 3 ", "0.01", "1000000"].map(parseQuantity)).toEqual(["2.5", "3", "0.01", "1000000"]);
    expect(["", "0", "-1", "1.005", "1000001", "دو"].map(parseQuantity)).toEqual(Array(6).fill(null));
  });

  it("a request needs a complete line and no date; monitoring sends none", () => {
    expect(fields(at({ dateText: "bad" }), request)).toEqual(["parts"]);
    expect(fields(at({ parts: [row({ quantity: "0" })] }), request)).toEqual(["parts"]);
    expect(fields(at({ parts: [row({ unitId: null })] }), request)).toEqual(["parts"]);
    const s = at({ dateText: "bad", parts: [row(), row({ isOther: false, partId: 7, other: "", note: " تابلو " })] });
    expect(fields(s, request)).toEqual([]);
    expect(buildCreateBody(s, request, null).part_lines).toEqual([
      { part_id: null, other_name: "سیم", unit_id: 4, quantity: "2.5", note: null },
      { part_id: 7, other_name: null, unit_id: 4, quantity: "2.5", note: "تابلو" },
    ]);
    expect(buildCreateBody(at({ parts: [row()] }), monitoring, null)).not.toHaveProperty("part_lines");
    expect(hiddenByTypeChange(request, monitoring, s).join()).toContain("ارسال نمی‌شود");
    expect(hiddenByTypeChange(request, failure, s).join()).toContain("قطعات مصرفی");
  });

  it("offers lines on failure work and requests only", () => {
    const others = [rtype(4, "TOPIC", { followup_mode: "OPTIONAL" }), rtype(5, "PERIODIC", { kind: null, is_system: false })];
    for (const t of others) {
      expect(buildCreateBody(at({ parts: [row()] }), t, null)).not.toHaveProperty("part_lines");
      expect(hiddenByTypeChange(request, t, at({ parts: [row()] })).join()).toContain("ارسال نمی‌شود");
    }
  });

  it("keeps lines in a draft, and three of them keep a form without text", () => {
    const s = at({ parts: [row({ quantity: "" }), row({ isOther: false, partId: null, other: "", unitId: null })] });
    const back = fromDraftPayload(toDraftPayload(s), { equipment: null, names: {} });
    expect(back.parts!.map((p) => ({ ...p, key: "" }))).toEqual(s.parts!.map((p) => ({ ...p, key: "" })));
    expect(isBlank(at({ description: "", parts: [row(), row(), row({ other: " " })] }))).toBe(true);
    expect(isBlank(at({ description: "", parts: [row(), row(), row()] }))).toBe(false);
  });

  it("drops a quantity typed against another unit, however the part is picked again", () => {
    const part = { id: 7, group_id: 1, group_code: "ELV", name: "p", unit_id: 5, unit_name: "متر", is_active: true };
    expect(takePart(row({ isOther: false, partId: null, unitId: 4, quantity: "3" }), part)).toMatchObject({ unitId: 5, quantity: "" });
    expect(takePart(row({ unitId: 5, quantity: "3" }), part)).not.toHaveProperty("quantity");
    expect(takePart(row({ unitId: null, quantity: "3" }), part)).not.toHaveProperty("quantity");
  });

  it("gives restored local rows fresh keys and keeps the requested stop", () => {
    const equipment = { id: 9, group_id: 1 } as FormState["equipment"];
    const s = at({ equipment, expectedEpisodeId: 70, parts: [row({ key: "row-1" }), row({ key: "row-1" })] });
    saveLocal(makeSnapshot(2, s, { draftId: null, version: null }));
    const [a, b] = loadLocal(2)!.form.parts!;
    expect(a.key).not.toBe(b.key);
    const back = fromDraftPayload(toDraftPayload(s), { equipment, names: {} });
    expect(buildCreateBody(back, request, null).expected_episode_id).toBe(70);
    // equipment left over from another type is not sent, so neither is its stop
    expect(buildCreateBody({ ...s, equipmentOpened: false }, request, null)).not.toHaveProperty("expected_episode_id");
  });

  it("appends the lines to the copied text, without their notes", () => {
    const report = {
      report_number: "05-ELV-001", report_type: { kind: "FAILURE", name_fa: "خرابی" }, equipment: null, group: { name: "g" },
      event_datetime: "2026-03-20T10:00:00Z", time_unknown: false, ended_at: null, description: "d", creator: { full_name: "c" }, participants: [],
      part_lines: [{ part_id: 1, name: "فیوز", unit_id: 4, unit_name: "عدد", quantity: 2, note: "محرمانه" }],
    } as unknown as ReportDetail;
    expect(reportText(report, false).split("\n").slice(-2)).toEqual(["قطعات مصرفی:", "- فیوز: ۲ عدد"]);
  });
});

describe("part lines in the form", () => {
  const ali = makeUser({ id: 2, username: "ali", full_name: "علی رضایی", role_code: "USER", role_label_fa: "کاربر", group_ids: [1] });
  const equip = { id: 9, equipment_code: "ELV-001", group_id: 1, group_code: "ELV", group_name: "آسانسور", description: null, is_active: true, created_at: ts, updated_at: ts };
  const fuse = { id: 7, group_id: 1, group_code: "ELV", name: "فیوز شیشه‌ای", unit_id: 4, unit_name: "عدد", is_active: true };

  it("opened from a stop: files a request for it, suggesting the listed part while the name is typed", async () => {
    const fetch = mockFetch({
      "POST /auth/refresh": () => json(200, tokenBody(ali)),
      "GET /reports/entry-config": () => json(200, cfg),
      "GET /report-types": () => json(200, [failure, request]),
      "GET /reports/drafts": () => json(200, []),
      "GET /reports/equipment-quick-pick": () => json(200, { recent: [], frequent: [] }),
      "GET /equipment/9": () => json(200, equip),
      "GET /parts": () => json(200, [fuse, { ...fuse, id: 8, group_id: 2, name: "فیوز در" }]),
      "GET /units": () => json(200, [{ id: 4, name: "عدد", is_active: true, usage_count: null }]),
      "POST /reports/drafts": () => json(201, { id: 1, version: 1, payload: {}, created_at: ts, updated_at: ts }),
      "POST /reports": () => json(201, { report_number: "05-ELV-002", created_at: ts }),
    });
    renderApp("/reports/new?stopped_equipment=9&request_for=70");
    await userEvent.click(await screen.findByRole("button", { name: "افزودن قطعه" }));
    expect(screen.queryByLabelText("تاریخ رویداد (شمسی)")).not.toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("قطعه ۱"), "فیوز");
    expect(screen.queryByRole("option", { name: "فیوز در" })).not.toBeInTheDocument(); // another group's part
    await userEvent.click(await screen.findByRole("option", { name: "فیوز شیشه‌ای" }));
    await userEvent.type(screen.getByLabelText("مقدار ۱"), "3");
    await userEvent.type(screen.getByLabelText("شرح گزارش"), "برای تابلو");
    await userEvent.click(screen.getByRole("button", { name: "ثبت گزارش" }));
    await waitFor(() => expect(fetch.count("POST /reports")).toBe(1));
    expect(fetch.calls.find((c) => c.method === "POST" && c.path === "/reports")!.body).toMatchObject({ report_type_id: 3, equipment_id: 9, expected_episode_id: 70,
      part_lines: [{ part_id: 7, other_name: null, unit_id: 4, quantity: "3", note: null }] });
  });

  it("after a refused request, reads the stop again before the author files", async () => {
    const fetch = mockFetch({
      "POST /auth/refresh": () => json(200, tokenBody(ali)),
      "GET /reports/entry-config": () => json(200, cfg),
      "GET /report-types": () => json(200, [failure, request]),
      "GET /reports/drafts": () => json(200, []),
      "GET /reports/equipment-quick-pick": () => json(200, { recent: [], frequent: [] }),
      "GET /equipment/9": () => json(200, equip),
      "GET /failure-summary/equipment/9": () => json(200, { equipment: { id: 9, code: "ELV-001" }, state: "RUNNING", open_episode: null }),
      "GET /parts": () => json(200, []),
      "GET /units": () => json(200, [{ id: 4, name: "عدد", is_active: true, usage_count: null }]),
      "POST /reports/drafts": () => json(201, { id: 1, version: 1, payload: {}, created_at: ts, updated_at: ts }),
      "POST /reports": () => json(409, { detail: "failure_state_changed" }),
    });
    renderApp("/reports/new?stopped_equipment=9&request_for=70");
    await userEvent.click(await screen.findByRole("button", { name: "افزودن قطعه" }));
    await userEvent.type(screen.getByLabelText("قطعه ۱"), "رله");
    await userEvent.type(screen.getByLabelText("مقدار ۱"), "1");
    await userEvent.click(screen.getByLabelText("واحد ۱"));
    await userEvent.click(await screen.findByRole("option", { name: "عدد" }));
    await userEvent.type(screen.getByLabelText("شرح گزارش"), "x");
    const before = fetch.count("GET /failure-summary/equipment/9");
    await userEvent.click(screen.getByRole("button", { name: "ثبت گزارش" }));
    await screen.findByText(/آن توقف دیگر باز نیست/);
    await waitFor(() => expect(fetch.count("GET /failure-summary/equipment/9")).toBeGreaterThan(before));
  });

  it("takes a name typed in full as the listed part, and any other text as «سایر»", async () => {
    const fetch = mockFetch({
      "POST /auth/refresh": () => json(200, tokenBody(ali)),
      "GET /reports/entry-config": () => json(200, cfg),
      "GET /report-types": () => json(200, [failure, request]),
      "GET /reports/drafts": () => json(200, []),
      "GET /reports/equipment-quick-pick": () => json(200, { recent: [], frequent: [] }),
      "GET /equipment/9": () => json(200, equip),
      "GET /parts": () => json(200, [fuse]),
      "GET /units": () => json(200, [{ id: 4, name: "عدد", is_active: true, usage_count: null }]),
      "POST /reports/drafts": () => json(201, { id: 1, version: 1, payload: {}, created_at: ts, updated_at: ts }),
      "POST /reports": () => json(201, { report_number: "05-ELV-002", created_at: ts }),
    });
    renderApp("/reports/new?stopped_equipment=9&request_for=70");
    const add = await screen.findByRole("button", { name: "افزودن قطعه" });
    await userEvent.click(add);
    await userEvent.type(screen.getByLabelText("قطعه ۱"), "فيوز  شیشه‌ای"); // Arabic «ي», double space
    await userEvent.tab();
    expect(screen.getByLabelText("قطعه ۱")).toHaveValue("فیوز شیشه‌ای");
    await userEvent.click(add);
    await userEvent.type(screen.getByLabelText("قطعه ۲"), "تسمه");
    expect(screen.getByText(/به‌عنوان «سایر» ثبت می‌شود/)).toBeInTheDocument();
    await userEvent.click(screen.getByLabelText("واحد ۲"));
    await userEvent.click(await screen.findByRole("option", { name: "عدد" }));
    await userEvent.type(screen.getByLabelText("مقدار ۱"), "1");
    await userEvent.type(screen.getByLabelText("مقدار ۲"), "2");
    await userEvent.type(screen.getByLabelText("شرح گزارش"), "x");
    await userEvent.click(screen.getByRole("button", { name: "ثبت گزارش" }));
    await waitFor(() => expect(fetch.count("POST /reports")).toBe(1));
    expect(fetch.calls.find((c) => c.method === "POST" && c.path === "/reports")!.body).toMatchObject({ part_lines: [
      { part_id: 7, other_name: null, unit_id: 4, quantity: "1" },
      { part_id: null, other_name: "تسمه", unit_id: 4, quantity: "2" },
    ] });
  });
});

describe("a request made from a report", () => {
  const ali = makeUser({ id: 2, username: "ali", full_name: "علی رضایی", role_code: "USER", role_label_fa: "کاربر", group_ids: [1] });
  const source = {
    id: 50, report_number: "05-ELV-007", can_request: true, equipment: { id: 9, code: "ELV-001" }, group: { id: 1, code: "ELV", name: "آسانسور" },
  };
  const routes = (over: Record<string, unknown> = {}) => mockFetch({
    "POST /auth/refresh": () => json(200, tokenBody(ali)),
    "GET /reports/entry-config": () => json(200, cfg),
    "GET /report-types": () => json(200, [failure, request]),
    "GET /reports/drafts": () => json(200, []),
    "GET /reports/equipment-quick-pick": () => json(200, { recent: [], frequent: [] }),
    "GET /reports/50": () => json(200, { ...source, ...over }),
    "GET /parts": () => json(200, []),
    "GET /units": () => json(200, [{ id: 4, name: "عدد", is_active: true, usage_count: null }]),
    "POST /reports/drafts": () => json(201, { id: 1, version: 1, payload: {}, created_at: ts, updated_at: ts }),
    "POST /reports": () => json(201, { report_number: "05-ELV-008", created_at: ts }),
  });

  it("locks equipment and group to the source and sends only the link", async () => {
    const fetch = routes();
    renderApp("/reports/new?source=50");
    expect(await screen.findByRole("link", { name: "05-ELV-007" })).toBeInTheDocument();
    expect(screen.queryByRole("combobox", { name: /^تجهیز|^گروه/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "تغییر نوع" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "افزودن قطعه" }));
    await userEvent.type(screen.getByLabelText("قطعه ۱"), "سیم");
    await userEvent.type(screen.getByLabelText("مقدار ۱"), "2");
    await userEvent.click(screen.getByRole("combobox", { name: "واحد ۱" }));
    await userEvent.click(screen.getByRole("option", { name: "عدد" }));
    await userEvent.type(screen.getByLabelText("شرح گزارش"), "لازم است");
    await userEvent.click(screen.getByRole("button", { name: "ثبت گزارش" }));
    await waitFor(() => expect(fetch.count("POST /reports")).toBe(1));
    for (const path of ["/reports/drafts", "/reports"]) {
      const body = fetch.calls.find((c) => c.method === "POST" && c.path === path)!.body as Record<string, unknown>;
      expect((body.payload ?? body) as object).toMatchObject({ source_report_id: 50 });
    }
    const sent = fetch.calls.find((c) => c.method === "POST" && c.path === "/reports")!.body;
    expect(sent).not.toHaveProperty("group_id");
    expect(sent).not.toHaveProperty("equipment_id");
  });

  it("resumes a draft made from a report with its link", async () => {
    const draft = { id: 1, version: 1, created_at: ts, updated_at: ts, payload: { report_type_id: 3, group_id: 1, source_report_id: 50, description: "لازم است" } };
    mockFetch({
      "POST /auth/refresh": () => json(200, tokenBody(ali)), "GET /reports/entry-config": () => json(200, cfg), "GET /report-types": () => json(200, [failure, request]),
      "GET /reports/drafts": () => json(200, [draft]), "GET /reports/equipment-quick-pick": () => json(200, { recent: [], frequent: [] }),
      "GET /reports/50": () => json(200, source), "GET /parts": () => json(200, []), "GET /units": () => json(200, []),
    });
    renderApp("/reports/new");
    expect(await screen.findByRole("link", { name: "05-ELV-007" })).toBeInTheDocument();
    expect(screen.queryByRole("combobox", { name: /^گروه/ })).not.toBeInTheDocument();
  });

  it("says so when the report takes no request", async () => {
    routes({ can_request: false });
    renderApp("/reports/new?source=50");
    expect(await screen.findByText("از این گزارش الان نمی‌توان درخواست قطعه ساخت.")).toBeInTheDocument();
  });

  it("keeps the link through a draft and never sends a contradicting field", () => {
    const link = { id: 50, number: null, equipmentCode: null, groupName: null };
    const s = at({ source: link, parts: [row()] });
    expect(fromDraftPayload(toDraftPayload(s), { equipment: null, names: {}, source: link }).source).toEqual(link);
    const body = buildCreateBody({ ...s, expectedEpisodeId: 70 }, request, null);
    expect(body.source_report_id).toBe(50);
    expect(body).not.toHaveProperty("expected_episode_id");
    expect(buildCreateBody(s, monitoring, null)).not.toHaveProperty("source_report_id");
  });
});
