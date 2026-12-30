import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { json, makeUser, mockFetch, renderApp, resetClientState, tokenBody } from "../test/utils";

beforeEach(() => resetClientState());
afterEach(() => resetClientState());

const item = (id: number, name: string, over: Record<string, unknown> = {}) => ({ id, name, group_id: null, is_active: true, usage_count: 0, ...over });
const groups = { items: [{ id: 3, name: "آسانسور", is_active: true }, { id: 4, name: "درب", is_active: false }], total: 2, limit: 100, offset: 0 };
const base = (user = makeUser()) => ({
  "POST /auth/refresh": () => json(200, tokenBody(user)),
  "GET /groups": () => json(200, groups),
  "GET /failure-types": () => json(200, [item(1, "قطعی برق", { usage_count: 4 }), item(2, "صدای موتور", { group_id: 3 })]),
});

describe("lists page", () => {
  it("lets a manager create a group item, offering active groups only, and reloads", async () => {
    const m = mockFetch({ ...base(), "POST /failure-types": () => json(201, item(9, "گیر کردن درب", { group_id: 3 })) });
    renderApp("/lists");
    await userEvent.click(await screen.findByRole("button", { name: /مورد جدید/ }));
    await userEvent.type(screen.getByLabelText("نام"), "گیر کردن درب");
    await userEvent.click(screen.getByRole("combobox", { name: "گروه" }));
    expect(screen.queryByRole("option", { name: "درب" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("option", { name: "آسانسور" }));
    await userEvent.click(screen.getByRole("button", { name: "ذخیره" }));
    await waitFor(() => expect(m.count("GET /failure-types")).toBe(2));
    expect(m.calls.find((c) => c.method === "POST" && c.path === "/failure-types")!.body).toEqual({ name: "گیر کردن درب", group_id: 3 });
    expect(m.calls.find((c) => c.path === "/failure-types")!.query.get("include_inactive")).toBe("true");
  });

  it("warns before renaming a used item and offers delete only for an unused one", async () => {
    const m = mockFetch({ ...base(), "PATCH /failure-types/1": () => json(200, item(1, "قطع برق")) });
    renderApp("/lists");
    expect(await screen.findByRole("button", { name: "حذف صدای موتور" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "حذف قطعی برق" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "تغییر نام قطعی برق" }));
    expect(screen.getByText(/۴ بار استفاده شده/)).toBeInTheDocument();
    await userEvent.clear(screen.getByLabelText("نام"));
    await userEvent.type(screen.getByLabelText("نام"), "قطع برق");
    await userEvent.click(screen.getByRole("button", { name: "ذخیره" }));
    await waitFor(() => expect(m.count("PATCH /failure-types/1")).toBe(1));
  });

  it("explains a refused delete and reloads the list", async () => {
    const m = mockFetch({ ...base(), "DELETE /failure-types/2": () => json(409, { detail: { code: "list_item_in_use" } }) });
    renderApp("/lists");
    await userEvent.click(await screen.findByRole("button", { name: "حذف صدای موتور" }));
    await userEvent.click(screen.getByRole("button", { name: "حذف" }));
    expect(await screen.findByText(/آن را غیرفعال کنید/)).toBeInTheDocument();
    await waitFor(() => expect(m.count("GET /failure-types")).toBe(2));
  });

  it("never shows one list's rows under the other tab, and deactivates on the right list", async () => {
    let answer!: (r: Response) => void; // held, so the moment before the second list arrives can be checked
    const held = new Promise<Response>((resolve) => { answer = resolve; });
    const m = mockFetch({
      ...base(),
      "GET /restore-actions": () => held,
      "POST /restore-actions/1/deactivate": () => json(200, item(1, "تعویض قطعه", { is_active: false })),
    });
    renderApp("/lists");
    await screen.findByText("قطعی برق");
    await userEvent.click(screen.getByRole("tab", { name: "اقدام‌های رفع" }));
    expect(screen.queryByText("قطعی برق")).not.toBeInTheDocument();
    answer(json(200, [item(1, "تعویض قطعه")]));
    await userEvent.click(await screen.findByRole("button", { name: "غیرفعال‌سازی تعویض قطعه" }));
    await userEvent.click(screen.getByRole("button", { name: "تأیید" }));
    await waitFor(() => expect(m.count("POST /restore-actions/1/deactivate")).toBe(1));
  });

  it("creates a restore action for every group, with no group choice", async () => {
    const m = mockFetch({
      ...base(),
      "GET /restore-actions": () => json(200, []),
      "POST /restore-actions": () => json(201, item(5, "تنظیم مجدد")),
    });
    renderApp("/lists");
    await userEvent.click(await screen.findByRole("tab", { name: "اقدام‌های رفع" }));
    await userEvent.click(screen.getByRole("button", { name: /مورد جدید/ }));
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("نام"), "تنظیم مجدد");
    await userEvent.click(screen.getByRole("button", { name: "ذخیره" }));
    await waitFor(() => expect(m.count("POST /restore-actions")).toBe(1));
    expect(m.calls.find((c) => c.method === "POST" && c.path === "/restore-actions")!.body).toEqual({ name: "تنظیم مجدد", group_id: null });
  });

  it("lets an EXPERT write his own group's failure types only", async () => {
    const m = mockFetch({
      ...base(makeUser({ role_code: "EXPERT", username: "exp", group_ids: [3] })),
      "GET /failure-types": () => json(200, [item(1, "قطعی برق", { usage_count: null }), item(2, "صدای موتور", { group_id: 3 })]),
      "POST /failure-types": () => json(201, item(9, "لرزش", { group_id: 3 })),
    });
    renderApp("/lists");
    expect(await screen.findByRole("button", { name: "تغییر نام صدای موتور" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "تغییر نام قطعی برق" })).not.toBeInTheDocument();
    expect(screen.getAllByRole("tab").map((t) => t.textContent)).toEqual(["انواع خرابی", "قطعات"]);
    await userEvent.click(screen.getByRole("button", { name: /مورد جدید/ }));
    await userEvent.type(screen.getByLabelText("نام"), "لرزش");
    await userEvent.click(screen.getByRole("combobox", { name: "گروه" }));
    expect(screen.queryByRole("option", { name: "همهٔ گروه‌ها" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("option", { name: "آسانسور" }));
    await userEvent.click(screen.getByRole("button", { name: "ذخیره" }));
    await waitFor(() => expect(m.count("POST /failure-types")).toBe(1));
    expect(m.calls.find((c) => c.method === "POST" && c.path === "/failure-types")!.body).toEqual({ name: "لرزش", group_id: 3 });
  });

  it("labels an EXPERT's item of a deactivated group, which the groups list omits, and offers no new item there", async () => {
    mockFetch({
      ...base(makeUser({ role_code: "EXPERT", username: "exp", group_ids: [7] })),
      "GET /groups": () => json(200, { items: [], total: 0, limit: 100, offset: 0 }),
      "GET /failure-types": () => json(200, [item(2, "صدای موتور", { group_id: 7 })]),
    });
    renderApp("/lists");
    expect(await screen.findByRole("cell", { name: "گروه غیرفعال" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("combobox", { name: "نمایش" }));
    expect(screen.getByRole("option", { name: "گروه غیرفعال" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /مورد جدید/ })).not.toBeInTheDocument();
  });

  it("is read-only for an AUDITOR", async () => {
    mockFetch(base(makeUser({ role_code: "AUDITOR", username: "aud" })));
    renderApp("/lists");
    await screen.findByText("قطعی برق");
    expect(screen.queryByRole("button", { name: /مورد جدید|تغییر نام|حذف|فعال‌سازی/ })).not.toBeInTheDocument();
  });
});
