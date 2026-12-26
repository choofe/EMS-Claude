import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { json, makeUser, mockFetch, renderApp, resetClientState, tokenBody } from "../../test/utils";

beforeEach(() => resetClientState());
afterEach(() => resetClientState());

const part = (id: number, name: string, over: Record<string, unknown> = {}) =>
  ({ id, name, group_id: null, group_code: null, unit_id: 1, unit_name: "عدد", is_active: true, ...over });
const own = part(2, "تسمه", { group_id: 3, group_code: "ELV" });
const groups = { items: [{ id: 3, name: "آسانسور", is_active: true }, { id: 4, name: "درب", is_active: true }], total: 2, limit: 100, offset: 0 };
const base = (user = makeUser()) => ({
  "POST /auth/refresh": () => json(200, tokenBody(user)),
  "GET /groups": () => json(200, groups),
  "GET /failure-types": () => json(200, []),
  "GET /units": () => json(200, [{ id: 1, name: "عدد", is_active: true, usage_count: 2 }, { id: 2, name: "متر", is_active: true, usage_count: 0 }]),
  "GET /parts": () => json(200, [part(1, "لامپ"), own]),
  "GET /parts/similar": () => json(200, [{ group_id: 4, group_code: "DOOR", name: "فیوز شیشه‌ای", unit_name: "عدد", is_active: true }]),
});
const expert = makeUser({ role_code: "EXPERT", group_ids: [3] });
const open = async (tab: string) => { renderApp("/lists"); await userEvent.click(await screen.findByRole("tab", { name: tab })); };
const choose = async (box: string, option: string) => {
  await userEvent.click(screen.getByRole("combobox", { name: box }));
  await userEvent.click(screen.getByRole("option", { name: option }));
};
const newPart = async (name: string) => {
  await userEvent.click(await screen.findByRole("button", { name: /قطعهٔ جدید/ }));
  await userEvent.type(screen.getByLabelText("نام قطعه"), name);
  await choose("واحد", "عدد");
};
const candidate = (id: number, lines: number) => ({ ...part(id, "فیوز", { group_id: 4, group_code: "DOOR" }), usage_count: lines });

describe("parts tab", () => {
  it("lets an EXPERT write his group's parts, but not the general ones, and shows no units tab", async () => {
    mockFetch(base(expert));
    await open("قطعات");
    expect(await screen.findByRole("button", { name: "ویرایش تسمه" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "ویرایش لامپ" })).not.toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: "واحدها" })).not.toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: "اقدام‌های رفع" })).not.toBeInTheDocument();
  });

  it("keeps an EXPERT's deactivated group in the view filter", async () => {
    mockFetch({ ...base(makeUser({ role_code: "EXPERT", group_ids: [3, 7] })), "GET /parts": () => json(200, [part(1, "لامپ"), part(8, "بلبرینگ", { group_id: 7, group_code: "OLD" })]) });
    await open("قطعات");
    await screen.findByText("بلبرینگ");
    await choose("نمایش", "OLD (غیرفعال)");
    expect(screen.queryByText("لامپ")).not.toBeInTheDocument();
  });

  it("blocks confirming a stale merge preview whose reload failed", async () => {
    let previews = 0;
    mockFetch({
      ...base(),
      "GET /parts/merge-preview": () => (++previews === 1 ? json(200, [candidate(5, 3)]) : json(500)),
      "POST /parts": () => json(409, { detail: { code: "part_merge_stale" } }),
    });
    await open("قطعات");
    await newPart("فیوز");
    await userEvent.click(screen.getByRole("button", { name: "ذخیره" }));
    await userEvent.click(await screen.findByRole("button", { name: "ادغام" }));
    expect(await screen.findByText(/این فهرست قدیمی است/)).toBeInTheDocument();
    await waitFor(() => expect(previews).toBe(2));
    expect(screen.getByRole("button", { name: "ادغام" })).toBeDisabled();
  });

  it("gives an AUDITOR no write control", async () => {
    mockFetch(base(makeUser({ role_code: "AUDITOR" })));
    await open("قطعات");
    expect(await screen.findByText("تسمه")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /قطعهٔ جدید|ویرایش|حذف/ })).not.toBeInTheDocument();
  });

  it("adds an EXPERT's general part without asking for a merge preview, after showing similar names", async () => {
    const m = mockFetch({ ...base(expert), "POST /parts": () => json(201, part(9, "فیوز")) });
    await open("قطعات");
    await newPart("فیوز");
    expect(await screen.findByText(/فیوز شیشه‌ای — درب/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "ذخیره" }));
    await waitFor(() => expect(m.count("POST /parts")).toBe(1));
    expect(m.count("GET /parts/merge-preview")).toBe(0);
    expect(m.calls.find((c) => c.method === "POST" && c.path === "/parts")!.body).toEqual({ name: "فیوز", unit_id: 1, group_id: null });
  });

  it("previews a merge, then re-previews a stale one and sends exactly the ids shown", async () => {
    let previews = 0;
    let posts = 0;
    const m = mockFetch({
      ...base(),
      "GET /parts/merge-preview": () => json(200, ++previews === 1 ? [candidate(5, 3)] : [candidate(5, 3), candidate(6, 0)]),
      "POST /parts": () => (++posts === 1 ? json(409, { detail: { code: "part_merge_stale" } }) : json(201, part(9, "فیوز"))),
    });
    await open("قطعات");
    await newPart("فیوز");
    await userEvent.click(screen.getByRole("button", { name: "ذخیره" }));
    expect(await screen.findByText(/۳ ردیف گزارش/)).toBeInTheDocument();
    expect(m.count("POST /parts")).toBe(0); // nothing is written before the confirmation
    await userEvent.click(screen.getByRole("button", { name: "ادغام" }));
    expect(await screen.findByText(/دوباره بررسی کنید/)).toBeInTheDocument();
    expect(await screen.findByText(/۰ ردیف گزارش/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "ادغام" }));
    await waitFor(() => expect(m.count("POST /parts")).toBe(2));
    const bodies = m.calls.filter((c) => c.method === "POST" && c.path === "/parts").map((c) => (c.body as { merge_part_ids: number[] }).merge_part_ids);
    expect(bodies).toEqual([[5], [5, 6]]);
  });

  it("sends only the changed field on edit and explains a refused delete", async () => {
    const m = mockFetch({
      ...base(),
      "PATCH /parts/2": () => json(200, own),
      "DELETE /parts/2": () => json(409, { detail: { code: "part_in_use" } }),
    });
    await open("قطعات");
    await userEvent.click(await screen.findByRole("button", { name: "ویرایش تسمه" }));
    await choose("واحد", "متر");
    await userEvent.click(screen.getByRole("button", { name: "ذخیره" }));
    await waitFor(() => expect(m.calls.find((c) => c.method === "PATCH")?.body).toEqual({ unit_id: 2 }));
    await userEvent.click(await screen.findByRole("button", { name: "حذف تسمه" }));
    await userEvent.click(screen.getByRole("button", { name: "حذف" }));
    expect(await screen.findByText(/آن را غیرفعال کنید/)).toBeInTheDocument();
  });
});

describe("units tab", () => {
  it("offers rename and delete only for an unused unit, and creates one", async () => {
    const m = mockFetch({ ...base(), "POST /units": () => json(201, { id: 3, name: "حلقه", is_active: true, usage_count: 0 }) });
    await open("واحدها");
    expect(await screen.findByRole("button", { name: "حذف متر" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "حذف عدد" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "تغییر نام عدد" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /واحد جدید/ }));
    await userEvent.type(screen.getByLabelText("نام واحد"), "حلقه");
    await userEvent.click(screen.getByRole("button", { name: "ذخیره" }));
    await waitFor(() => expect(m.calls.find((c) => c.method === "POST" && c.path === "/units")?.body).toEqual({ name: "حلقه" }));
  });
});
