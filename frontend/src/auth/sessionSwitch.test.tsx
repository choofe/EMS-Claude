import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { act, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { json, makeUser, mockFetch, renderApp, resetClientState, tokenBody } from "../test/utils";
import { getAccessToken, refreshSession, request } from "../api/http";
import { loadLocal, makeSnapshot, saveLocal } from "../lib/localDraft";
import { bindTab } from "../lib/tabSession";
import { emptyState } from "../pages/report/reportForm";

beforeEach(() => resetClientState());
afterEach(() => resetClientState());

const KEY = "ems.sessionUser";
const boss = makeUser();
const sara = makeUser({ id: 8, username: "sara", full_name: "سارا" });
const summary = { active_users: 0, inactive_users: 0, active_equipment: 0, inactive_equipment: 0, active_groups: 0, groups: [] };
const app = (over: Record<string, () => Response> = {}) => ({
  "POST /auth/refresh": () => json(200, tokenBody(boss)),
  "GET /dashboard/summary": () => json(200, summary),
  ...over,
});
/** What this tab sees when another tab changes the signed-in account. */
const otherTab = (value: string) => act(() => { localStorage.setItem(KEY, value); window.dispatchEvent(new StorageEvent("storage", { key: KEY })); });
const snap = () => makeSnapshot(boss.id, { ...emptyState(), description: "متن" }, { draftId: null, version: null });
const code = (p: Promise<unknown>) => p.then(() => "sent", (e: { code: string }) => e.code);

describe("another account takes over the browser", () => {
  it("shows the signed-in name beside the account button", async () => {
    mockFetch(app());
    renderApp("/dashboard");
    expect(await screen.findByTestId("current-user")).toHaveTextContent(boss.full_name);
    expect(localStorage.getItem(KEY)).toBe(String(boss.id));
  });

  it.each([
    [String(sara.id), "کاربر دیگری وارد شده است"],
    ["0", "نشست شما پایان یافته است"],
  ])("replaces the page and stops every request (owner %s)", async (value, title) => {
    const m = mockFetch(app());
    renderApp("/dashboard");
    await screen.findByTestId("current-user");
    const before = m.calls.length;
    await otherTab(value);
    expect(await screen.findByRole("heading", { name: title })).toBeInTheDocument();
    expect(screen.queryByTestId("current-user")).not.toBeInTheDocument();
    expect(getAccessToken()).toBeNull();
    expect(await code(request("/reports/drafts", { method: "POST", body: {} }))).toBe("session_changed");
    expect(await code(request("/auth/logout", { method: "POST", auth: false, csrf: true }))).toBe("session_changed");
    expect(await code(refreshSession())).toBe("session_changed");
    expect(m.calls.length).toBe(before);
  });

  it("is noticed at the next request even if no event arrived", async () => {
    const m = mockFetch({});
    bindTab(boss.id);
    localStorage.setItem(KEY, String(sara.id));
    expect(await code(request("/reports", { method: "POST", body: {} }))).toBe("session_changed");
    expect(m.calls.length).toBe(0);
  });

  it("a renewed token of another account is not used and the request is not repeated", async () => {
    // the storage record is not updated: only the answer of the server tells
    const m = mockFetch({ "POST /reports": () => json(401, { detail: "not_authenticated" }), "POST /auth/refresh": () => json(200, tokenBody(sara)) });
    bindTab(boss.id);
    expect(await code(request("/reports", { method: "POST", body: {} }))).toBe("session_changed");
    expect(m.count("POST /reports")).toBe(1);
    expect(getAccessToken()).toBeNull();
  });

  it("the same account renews and repeats as before", async () => {
    let n = 0;
    mockFetch({ "GET /x": () => (n++ ? json(200, {}) : json(401, {})), "POST /auth/refresh": () => json(200, tokenBody(boss)) });
    bindTab(boss.id);
    expect(await code(request("/x"))).toBe("sent");
  });

  it("the old tab cannot write its local copy back", () => {
    bindTab(boss.id);
    localStorage.setItem(KEY, String(sara.id));
    saveLocal(snap());
    expect(loadLocal(boss.id)).toBeNull();
  });

  it("signing out tells the other tabs before the server is called", async () => {
    let seen: string | null = null;
    mockFetch(app({ "GET /reports/drafts": () => { seen = localStorage.getItem(KEY); return json(200, []); }, "POST /auth/logout": () => json(204) }));
    renderApp("/dashboard");
    await userEvent.click(await screen.findByRole("button", { name: "حساب کاربری" }));
    await userEvent.click(await screen.findByRole("menuitem", { name: "خروج" }));
    expect(await screen.findByRole("heading", { name: "ورود به سامانه" })).toBeInTheDocument();
    expect(seen).toBe("0");
  });
});

describe("the report form left open by the previous account", () => {
  it("saves no draft and keeps no copy, even when the page is hidden afterwards", async () => {
    const ts = "2026-03-20T20:30:00";
    const user = makeUser({ id: 2, role_code: "USER", role_label_fa: "کاربر", group_ids: [1] });
    const m = mockFetch({
      "POST /auth/refresh": () => json(200, tokenBody(user)),
      "GET /reports/entry-config": () => json(200, { default_labor_minutes: 30, max_participant_minutes: 1440, max_participants: 30, max_description_length: 5000, future_tolerance_minutes: 5, groups: [] }),
      "GET /report-types": () => json(200, [{ id: 5, code: "T", name_fa: "تعمیر خرابی جزئی", is_failure: true, labor_mode: "REQUIRED", equipment_mode: "REQUIRED", help_fa: null, is_active: true, created_at: ts, updated_at: ts }]),
      "GET /reports/drafts": () => json(200, []),
      "GET /reports/equipment-quick-pick": () => json(200, { recent: [], frequent: [] }),
      "GET /equipment": () => json(200, { items: [], total: 0, limit: 20, offset: 0 }),
    });
    saveLocal(makeSnapshot(user.id, { ...emptyState(), description: "متن پیش از تعویض", typeId: 5 }, { draftId: null, version: null }));
    renderApp("/reports/new");
    await userEvent.type(await screen.findByLabelText("شرح گزارش"), " و ادامه");
    await otherTab(String(sara.id));
    const before = m.calls.length;
    localStorage.removeItem("ems.reportForm.2"); // what the other account's sign-in does
    act(() => {
      Object.defineProperty(document, "visibilityState", { value: "hidden", configurable: true });
      document.dispatchEvent(new Event("visibilitychange"));
    });
    Object.defineProperty(document, "visibilityState", { value: "visible", configurable: true });
    await act(() => new Promise((r) => setTimeout(r, 1200)));
    expect(screen.queryByLabelText("شرح گزارش")).not.toBeInTheDocument();
    expect(m.calls.length).toBe(before);
    expect(localStorage.getItem("ems.reportForm.2")).toBeNull();
  });
});
