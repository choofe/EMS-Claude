import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { json, makeUser, mockFetch, renderApp, resetClientState, tokenBody } from "../../test/utils";
import type { EntryConfig, ReportType } from "../../api/types";
import { errorMessage } from "../../i18n/messages";
import { ApiError } from "../../api/http";
import { loadLocal, makeSnapshot, saveLocal } from "../../lib/localDraft";
import { buildCreateBody, canAttach, emptyState, fromDraftPayload, isBlank, isUntouched, toDraftPayload, validate, type FormState, type PartRow } from "./reportForm";

beforeEach(() => resetClientState());
afterEach(() => resetClientState());

const ts = "2026-03-20T20:30:00";
const cfg: EntryConfig = {
  favorites_only: false, max_favorite_people: 25, default_labor_minutes: 30, max_participant_minutes: 1440, max_participants: 30,
  max_description_length: 5000, future_tolerance_minutes: 5, failure_advisory_minutes: 20, groups: [{ id: 1, code: "ELV", name: "آسانسور" }],
};
const rtype = (id: number, kind: string, name: string): ReportType => ({
  id, code: kind, name_fa: name, is_failure: false, labor_mode: "NONE", equipment_mode: "OPTIONAL", help_fa: null, is_system: true, kind,
  followup_mode: "NONE", is_active: true, created_at: ts, updated_at: ts });
const topic = rtype(4, "TOPIC", "موضوعی");
const request = rtype(3, "MATERIAL_REQUEST", "درخواست متریال");
const failure = rtype(1, "FAILURE", "خرابی");
const row = (o: Partial<PartRow> = {}): PartRow => ({ key: "row-1", isOther: true, partId: null, other: "سیم", unitId: 4, quantity: "2", note: "", ...o });
const at = (o: Partial<FormState> = {}): FormState => ({ ...emptyState(), typeId: 4, groupId: 1, description: "x", ...o });
const pending = { description: " لازم است ", parts: [row()] };

describe("attached request logic", () => {
  it("is carried by a topic and by work on a stop that stays open, only", () => {
    expect(canAttach(topic, at())).toBe(true);
    expect(canAttach(failure, at({ outcome: "STOPPED" }))).toBe(true);
    expect(canAttach(failure, at({ outcome: "STOPPED", expectedEpisodeId: 7 }))).toBe(true);
    expect(canAttach(failure, at({ outcome: "STOPPED", noticeOnly: true }))).toBe(false);
    expect(canAttach(failure, at({ outcome: "RESTORED", expectedEpisodeId: 7 }))).toBe(false);
    expect(canAttach(failure, at({ outcome: "RESTORED" }))).toBe(false);
    expect(canAttach(request, at())).toBe(false);
  });

  it("is validated and sent only with a base that can carry it", () => {
    const fields = (s: FormState, t: ReportType) => validate(s, t, cfg).map((i) => i.field);
    expect(fields(at({ request: { description: "", parts: [] } }), topic)).toEqual(["request", "request"]);
    expect(fields(at({ request: { description: "a", parts: [row({ quantity: "0" })] } }), topic)).toEqual(["request"]);
    expect(buildCreateBody(at({ request: pending }), topic, null).attached_request).toEqual({
      description: "لازم است", part_lines: [{ part_id: null, other_name: "سیم", unit_id: 4, quantity: "2", note: null }] });
    expect(buildCreateBody(at({ request: pending, typeId: 3 }), request, null)).not.toHaveProperty("attached_request");
  });

  it("survives the draft and the local copy, and counts toward keeping the form", () => {
    const s = at({ request: pending });
    const back = fromDraftPayload(toDraftPayload(s), { equipment: null, names: {} });
    expect({ ...back.request!, parts: back.request!.parts.map((p) => ({ ...p, key: "row-1" })) }).toEqual(pending);
    saveLocal(makeSnapshot(2, s, { draftId: null, version: null }));
    expect(loadLocal(2)!.form.request!.parts[0].key).not.toBe("row-1");
    expect(isBlank(at({ description: "", request: pending }))).toBe(false);
  });

  it("names the request in its own errors", () => {
    expect(errorMessage(new ApiError(422, "part_inactive", { in_request: true }))).toMatch(/^در درخواست قطعه: /);
  });
});

describe("attached request on the form", () => {
  const ali = makeUser({ id: 2, username: "ali", full_name: "علی رضایی", role_code: "USER", role_label_fa: "کاربر", group_ids: [1] });
  const routes = (payload: object) => mockFetch({
    "POST /auth/refresh": () => json(200, tokenBody(ali)),
    "GET /reports/entry-config": () => json(200, cfg),
    "GET /report-types": () => json(200, [failure, request, topic]),
    "GET /reports/drafts": () => json(200, [{ id: 1, version: 1, created_at: ts, updated_at: ts, payload }]),
    "PUT /reports/drafts/1": () => json(200, { id: 1, version: 2, created_at: ts, updated_at: ts, payload }),
    "GET /reports/equipment-quick-pick": () => json(200, { recent: [], frequent: [] }),
    "GET /parts": () => json(200, []),
    "GET /units": () => json(200, [{ id: 4, name: "عدد", is_active: true, usage_count: null }]),
    "POST /reports": () => json(201, { report_number: "05-ELV-010", created_at: ts, attached_request: { id: 11, report_number: "05-ELV-011" } }),
  });
  const line = { part_id: null, other_name: "سیم", unit_id: 4, quantity: "2", note: null };
  const draft = { report_type_id: 4, group_id: 1, description: "موضوع", attached_request: { description: "لازم است", part_lines: [line] } };

  it("resumes it, files both and shows both numbers", async () => {
    const fetch = routes(draft);
    renderApp("/reports/new");
    expect(await screen.findByDisplayValue("لازم است")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "ثبت گزارش" }));
    expect(await screen.findByText("05-ELV-011")).toBeInTheDocument();
    expect(fetch.calls.find((c) => c.method === "POST" && c.path === "/reports")!.body).toMatchObject({
      attached_request: { description: "لازم است", part_lines: [line] } });
  });

  it("deletes it only after confirmation, without filing the report", async () => {
    const fetch = routes(draft);
    renderApp("/reports/new");
    await userEvent.click(await screen.findByRole("button", { name: "حذف درخواست" }));
    expect(screen.getByDisplayValue("لازم است")).toBeInTheDocument();
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "حذف" }));
    await waitFor(() => expect(screen.queryByDisplayValue("لازم است")).not.toBeInTheDocument());
    expect(await screen.findByRole("button", { name: "افزودن درخواست قطعه - اختیاری" })).toBeInTheDocument(); // after the dialog is gone
    expect(fetch.count("POST /reports")).toBe(0);
  });

  it("asks before filing a base that cannot carry it", async () => {
    const fetch = routes({ ...draft, report_type_id: 3, part_lines: [line] });
    renderApp("/reports/new");
    expect(await screen.findByText(/نمی‌توان همراهش قطعه درخواست کرد/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "ثبت گزارش" }));
    expect(fetch.count("POST /reports")).toBe(0);
    await userEvent.click(await screen.findByRole("button", { name: "ثبت و حذف درخواست" }));
    await waitFor(() => expect(fetch.count("POST /reports")).toBe(1));
    expect(fetch.calls.find((c) => c.method === "POST" && c.path === "/reports")!.body).not.toHaveProperty("attached_request");
  });

  it("warns about lines an old topic draft holds, which are not sent", async () => {
    routes({ report_type_id: 4, group_id: 1, description: "موضوع", part_lines: [line] });
    renderApp("/reports/new");
    expect(await screen.findByText(/ارسال نمی‌شود: سیم/)).toBeInTheDocument();
  });
});

describe("the base report changes under a pending request", () => {
  const ali = makeUser({ id: 2, username: "ali", full_name: "علی رضایی", role_code: "USER", role_label_fa: "کاربر", group_ids: [1] });

  it("says it cannot be carried, then that it is attached again", async () => {
    mockFetch({
      "POST /auth/refresh": () => json(200, tokenBody(ali)),
      "GET /reports/entry-config": () => json(200, cfg),
      "GET /report-types": () => json(200, [failure, request, topic]),
      "GET /reports/drafts": () => json(200, []),
      "GET /reports/equipment-quick-pick": () => json(200, { recent: [], frequent: [] }),
      "GET /parts": () => json(200, []),
      "GET /units": () => json(200, []),
    });
    renderApp("/reports/new");
    await userEvent.click(await screen.findByRole("radio", { name: /موضوعی/ }));
    await userEvent.click(screen.getByRole("button", { name: "افزودن درخواست قطعه - اختیاری" }));
    await userEvent.type(screen.getByLabelText("شرح درخواست"), "لامپ");
    const change = async (to: RegExp) => {
      await userEvent.click(screen.getByRole("button", { name: "تغییر نوع" }));
      await userEvent.click(await screen.findByRole("radio", { name: to }));
    };
    await change(/درخواست متریال/);
    expect(await screen.findByText(/نمی‌توان همراهش قطعه درخواست کرد/)).toBeInTheDocument();
    await change(/موضوعی/);
    expect(await screen.findByText("درخواست قطعه دوباره همراه این گزارش است.")).toBeInTheDocument();
    expect(screen.getByLabelText("شرح درخواست")).toHaveValue("لامپ");
  });
});

describe("review fixes on a request made from a report", () => {
  const link = { id: 50, number: "05-ELV-007", equipmentCode: null, groupName: "آسانسور", groupId: 1 };

  it("takes the source's group for a draft without one, and never blocks on the hidden group box", () => {
    const payload = { report_type_id: 3, source_report_id: 50, description: "x" };
    expect(fromDraftPayload(payload, { equipment: null, names: {}, source: link }).groupId).toBe(1);
    const unknown = fromDraftPayload(payload, { equipment: null, names: {}, source: { ...link, groupId: undefined } });
    expect(validate(unknown, request, cfg).map((i) => i.field)).not.toContain("group");
  });

  it("counts a chosen type or a single typed row as something a late prefill must not replace", () => {
    expect(isUntouched(emptyState())).toBe(true);
    expect(isUntouched({ ...emptyState(), typeId: 3 })).toBe(false);
    expect(isUntouched({ ...emptyState(), parts: [row()] })).toBe(false);
  });
});
