import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { apiDay, defaultRange, hoursText, percentText } from "../../lib/kpi";
import { json, makeUser, mockFetch, renderApp, resetClientState, tokenBody } from "../../test/utils";

beforeEach(() => resetClientState());
afterEach(() => resetClientState());

const metric = (key: string, title_fa: string, provisional = false) => ({ key, title_fa, unit: "count", formula_fa: `فرمول ${key}`, date_basis_fa: "شروع توقف", provisional });
const catalog = [metric("failures", "تعداد خرابی"), metric("stop_to_restore", "توقف تا رفع"), metric("availability", "دسترس‌پذیری", true), metric("mtbf", "MTBF", true), metric("causes", "فراوانی علت")];
const rel = { equipment_count: 4, operating_minutes: 0, downtime_minutes: 0, failures: 0, availability: null, mtbf_minutes: null };
const state = {
  failures: { total: 7, series: [{ key: "1405-09", count: 7 }] },
  stop_to_restore: { count: 3, mean_minutes: 750, median_minutes: 45, monthly: [] },
  open_stops: { count: 1, oldest: { episode_id: 9, equipment: { id: 5, code: "ELV-05" }, started_at: "2026-12-30T06:00:00Z", age_minutes: 2880, downtime_minutes: 1920 } },
  reliability: { ...rel, until: "2026-12-31T20:30:00Z", monthly: [] },
};
const analysis = {
  top_equipment: [{ equipment: { id: 5, code: "ELV-05" }, stops: 4 }],
  causes: [
    { kind: "ITEM", item_id: 1, name: "موتور", group_id: 1, stops: 3 },
    { kind: "ITEM", item_id: 2, name: "موتور", group_id: null, stops: 2 },
    { kind: "NONE", item_id: null, name: null, group_id: null, stops: 1 },
  ],
  sessions: { closed_stops: 3, mean_sessions: 1.33, single_session_stops: 2, single_session_share: 0.6667, monthly: [] },
  top_stops: [{ episode_id: 9, equipment: { id: 5, code: "ELV-05" }, started_at: "2026-12-30T06:00:00Z", ended_at: null, sessions: 2 }],
};
const ref = (id: number, name: string) => ({ id, code: `G${id}`, name });
const four = [ref(1, "آسانسور"), ref(2, "پله‌برقی"), ref(3, "درب"), ref(4, "برق")];
const kinds = (total: number) => ({ failure: total, monitoring: 0, topic: 0, material_request: 0, other: 0, total });
const activities = {
  reports: { ...kinds(9), series: [{ key: "1405-09", ...kinds(9) }], by_group: four.map((g, i) => ({ group: g, ...kinds([3, 5, 1, 0][i]) })) },
  repair_sessions: { total: 4, series: [{ key: "1405-09", count: 4 }], by_group: [] },
  requested_parts: [{ equipment: { id: 5, code: "ELV-05" }, lines: 6 }],
};
const hours = { failure: 300, monitoring: 120, other: 0, total: 420 };
const labor = { ...hours, series: [{ key: "1405-09", ...hours }], by_group: four.map((g) => ({ group: g, ...hours })), people: [{ user: { id: 2, full_name: "علی رضایی" }, ...hours }] };
const membership = { member_minutes: 120, non_member_minutes: 60, total_minutes: 180 };
const mine = {
  ...membership, by_kind: { failure: 180, monitoring: 0, other: 0, total: 180 }, series: [{ key: "1405-09-01", ...membership }],
  non_member: [{ group_name: "پله‌برقی", equipment_code: "ESC-01", report_type: "خرابی", minutes: 60 }], my_reports: kinds(2),
};
const byGroup = [{ group: four[0], equipment_count: 2, failures: 3, failures_per_equipment: 1.5, downtime_minutes: 60, availability: 0.9, closed_stops: 3, mean_restore_minutes: 280 }];
const plain = () => makeUser({ id: 2, username: "ali", role_code: "USER", role_label_fa: "کاربر", group_ids: [1] });
const group = (id: number, name: string) => ({ id, code: `G${id}`, name, description: null, is_active: true });
const routes = (user = makeUser()) => ({
  "POST /auth/refresh": () => json(200, tokenBody(user)),
  "GET /dashboard/summary": () => json(200, { active_users: 5, inactive_users: 0, active_equipment: 4, inactive_equipment: 0, active_groups: 2, groups: [] }),
  "GET /groups": () => json(200, { items: [group(1, "آسانسور"), group(2, "پله‌برقی")], total: 2, limit: 100, offset: 0 }),
  "GET /kpi/catalog": () => json(200, catalog),
  "GET /kpi/failures/state": () => json(200, { ...state, by_group: byGroup }),
  "GET /kpi/activities": () => json(200, activities),
  "GET /kpi/labor": () => json(200, labor),
  "GET /kpi/labor/me": () => json(200, mine),
  "GET /kpi/failures/analysis": () => json(200, analysis),
});
const expert = () => makeUser({ id: 3, username: "exp", role_code: "EXPERT", role_label_fa: "کارشناس", group_ids: [1] });
const figure = (name: string) => screen.findByRole("group", { name });

describe("failure state tab", () => {
  it("shows server figures with sample sizes, «آزمایشی», dashes and help, and sends the range and period", async () => {
    const m = mockFetch(routes());
    renderApp("/dashboard?tab=state");
    const mean = await figure("میانگین توقف تا رفع");
    expect(mean).toHaveTextContent("۱۲٫۵ ساعت");
    expect(mean).toHaveTextContent("از ۳ توقف بسته");
    const availability = await figure("دسترس‌پذیری");
    expect(within(availability).getByText("—")).toBeInTheDocument(); // zero denominator
    expect(within(availability).getByText("آزمایشی")).toBeInTheDocument();
    expect(availability).not.toHaveTextContent("تا پایان"); // nothing was computed
    expect(screen.getByRole("link", { name: "ELV-05" })).toHaveAttribute("href", "/episodes/9");
    await userEvent.click(within(availability).getByRole("button", { name: "راهنمای دسترس‌پذیری" }));
    expect(await screen.findByRole("dialog")).toHaveTextContent("فرمول availability");
    await userEvent.click(screen.getByRole("button", { name: "بستن" }));

    const query = () => m.calls.filter((c) => c.path === "/kpi/failures/state").at(-1)!.query;
    expect(query().get("period")).toBe("month");
    expect(query().get("date_from")).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    expect(query().has("group_id")).toBe(false);
    await userEvent.click(await screen.findByRole("button", { name: "روزانه" })); // after the dialog has closed
    await waitFor(() => expect(query().get("period")).toBe("day"));
    expect(screen.getByRole("group", { name: "تعداد خرابی" })).toBeInTheDocument(); // a switch does not blank the tab
    await userEvent.click(screen.getByRole("combobox", { name: "گروه" }));
    await userEvent.click(screen.getByRole("option", { name: "پله‌برقی" }));
    await waitFor(() => expect(query().get("group_id")).toBe("2"));
  });

  it("sends nothing for an unreadable date and hides the old figures", async () => {
    const m = mockFetch(routes());
    renderApp("/dashboard?tab=state");
    await figure("تعداد خرابی");
    await userEvent.clear(screen.getByLabelText("از تاریخ (شمسی)"));
    const before = m.count("GET /kpi/failures/state");
    expect(screen.queryByRole("group", { name: "تعداد خرابی" })).not.toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("از تاریخ (شمسی)"), "1499/01/01");
    expect(screen.getByText("تاریخ شروع بعد از تاریخ پایان است.")).toBeInTheDocument();
    expect(m.count("GET /kpi/failures/state")).toBe(before);
  });

  it("shows a refusal instead of figures", async () => {
    mockFetch({ ...routes(), "GET /kpi/failures/state": () => json(404, { detail: "group_not_found" }) });
    renderApp("/dashboard?tab=state");
    expect(await screen.findByText("گروه پیدا نشد.")).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: "تعداد خرابی" })).not.toBeInTheDocument();
  });
});

describe("without the catalog", () => {
  it("shows the error and no unmarked figures", async () => {
    const m = mockFetch({ ...routes(), "GET /kpi/catalog": () => json(403, { detail: "forbidden" }) });
    renderApp("/dashboard?tab=state");
    expect(await screen.findByText("شما اجازهٔ انجام این کار را ندارید.")).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: "دسترس‌پذیری" })).not.toBeInTheDocument();
    expect(m.count("GET /kpi/failures/state")).toBe(0);
  });
});

describe("failure analysis tab", () => {
  it("names causes, marks same-named ones with their owner, links, and asks for ten equipment", async () => {
    const m = mockFetch(routes());
    renderApp("/dashboard?tab=analysis");
    expect(await screen.findByText("موتور (آسانسور)")).toBeInTheDocument();
    expect(screen.getByText("موتور (مشترک)")).toBeInTheDocument();
    expect(screen.getByText("بدون عامل ثبت‌شده")).toBeInTheDocument();
    expect(await figure("رفع در یک نشست")).toHaveTextContent("۶۶٫۶٪");
    expect(screen.getByRole("link", { name: "مشاهده" })).toHaveAttribute("href", "/episodes/9");
    await userEvent.click(screen.getByRole("button", { name: "۱۰" }));
    await waitFor(() => expect(m.calls.filter((c) => c.path === "/kpi/failures/analysis").at(-1)!.query.get("top")).toBe("10"));
  });
});

describe("dashboard access", () => {
  it("EXPERT: menu link, failure tabs only, own groups only, no organization summary", async () => {
    const m = mockFetch(routes(expert()));
    renderApp("/dashboard?tab=summary");
    await figure("تعداد خرابی");
    expect(screen.getByRole("link", { name: "داشبورد" })).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: "نمای کلی" })).not.toBeInTheDocument();
    expect(m.count("GET /dashboard/summary")).toBe(0);
    await userEvent.click(screen.getByRole("combobox", { name: "گروه" }));
    expect(screen.getByRole("option", { name: "آسانسور" })).toBeInTheDocument();
    expect(screen.queryByRole("option", { name: "پله‌برقی" })).not.toBeInTheDocument();
  });

  it("USER: own panel only, last 60 days, and nothing about others is requested", async () => {
    const m = mockFetch({ ...routes(plain()), "GET /kpi/catalog": () => json(200, [metric("my_hours", "ساعت کار من")]) });
    renderApp("/dashboard?tab=hours");
    expect(await figure("مجموع ساعت من")).toHaveTextContent("۳ ساعت");
    expect(await figure("در گروه‌های غیرعضو")).toHaveTextContent("۱ ساعت");
    expect(screen.getByRole("table", { name: "کار در گروه‌های غیرعضو" })).toHaveTextContent("ESC-01");
    expect(screen.getByRole("link", { name: "ساعت کار من" })).toBeInTheDocument();
    expect(screen.queryByRole("tab")).not.toBeInTheDocument();
    expect(m.calls.filter((c) => c.path.startsWith("/kpi")).map((c) => c.path).sort()).toEqual(["/kpi/catalog", "/kpi/labor/me"]);
    expect(m.count("GET /groups")).toBe(0);
    const q = m.calls.find((c) => c.path === "/kpi/labor/me")!.query;
    expect((Date.parse(q.get("date_to")!) - Date.parse(q.get("date_from")!)) / 86_400_000).toBe(59);
  });

  it("USER: a range the server refuses shows the limit in days", async () => {
    mockFetch({ ...routes(plain()), "GET /kpi/labor/me": () => json(422, { detail: { code: "date_range_too_long", max_days: 60 } }) });
    renderApp("/dashboard");
    expect(await screen.findByText("بازهٔ تاریخ حداکثر ۶۰ روز است.")).toBeInTheDocument();
  });
});

describe("activities and hours tabs", () => {
  it("shows counts by kind, sessions, requested parts and the group table", async () => {
    const m = mockFetch(routes());
    renderApp("/dashboard?tab=activities");
    expect(await figure("مجموع گزارش‌ها")).toHaveTextContent("۹");
    expect(await figure("نشست‌های تعمیر")).toHaveTextContent("۴");
    expect(screen.getByRole("link", { name: "ELV-05" })).toHaveAttribute("href", "/equipment/5");
    expect(screen.getByRole("table", { name: "گزارش‌ها به تفکیک گروه" })).toHaveTextContent("پله‌برقی");
    await userEvent.click(screen.getByRole("button", { name: "۵" }));
    await waitFor(() => expect(m.calls.filter((c) => c.path === "/kpi/activities").at(-1)!.query.get("top")).toBe("5"));
  });

  it("keeps monitoring hours apart and tells an EXPERT what a person's hours cover", async () => {
    mockFetch(routes(expert()));
    renderApp("/dashboard?tab=hours");
    expect(await figure("ساعت پایش")).toHaveTextContent("۲ ساعت");
    expect(await figure("ساعت خرابی")).toHaveTextContent("۵ ساعت");
    expect(screen.getByRole("table", { name: "ساعت کار به تفکیک فرد" })).toHaveTextContent("علی رضایی");
    expect(screen.getByRole("alert")).toHaveTextContent("فقط از گزارش‌های گروه‌های شماست");
  });
});

describe("own hours tab", () => {
  it.each([["EXPERT", expert()], ["MANAGEMENT", makeUser()]])("%s has it, with no person or group sent and no 60-day note", async (_, who) => {
    const m = mockFetch({ ...routes(who), "GET /kpi/catalog": () => json(200, [metric("my_hours", "ساعت کار من")]) });
    renderApp("/dashboard?tab=mine");
    expect(await figure("مجموع ساعت من")).toHaveTextContent("۳ ساعت");
    expect(screen.queryByText(/حداکثر ۶۰ روز/)).not.toBeInTheDocument();
    const q = m.calls.find((c) => c.path === "/kpi/labor/me")!.query;
    expect([...q.keys()].sort()).toEqual(["date_from", "date_to", "period"]);
  });

  it("is not offered to an AUDITOR, who records no work", async () => {
    mockFetch(routes(makeUser({ id: 4, username: "aud", role_code: "AUDITOR", role_label_fa: "بازرس" })));
    renderApp("/dashboard?tab=state");
    await figure("تعداد خرابی");
    expect(screen.queryByRole("tab", { name: "ساعت کار من" })).not.toBeInTheDocument();
  });
});

describe("group comparison", () => {
  it("orders groups by report count, shows three, then all, without a group filter", async () => {
    const m = mockFetch(routes());
    renderApp("/dashboard?tab=compare");
    const table = await screen.findByRole("table", { name: "ساعت کار گروه‌ها به تفکیک" });
    const names = () => within(table).getAllByRole("row").slice(1).map((r) => r.firstChild!.textContent);
    expect(names()).toEqual(["پله‌برقی", "آسانسور", "درب"]);
    expect(screen.queryByRole("combobox", { name: "گروه" })).not.toBeInTheDocument();
    expect(screen.getByText("۱٫۵ (۳ از ۲)")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "همهٔ گروه‌ها" }));
    expect(names()).toEqual(["پله‌برقی", "آسانسور", "درب", "برق"]);
    expect(m.calls.filter((c) => c.path.startsWith("/kpi")).every((c) => !c.query.has("group_id"))).toBe(true);
  });

  it("keeps a group that has a carried-over stop but no report in the range", async () => {
    const carried = { ...byGroup[0], group: ref(9, "قدیمی") };
    mockFetch({ ...routes(), "GET /kpi/failures/state": () => json(200, { ...state, by_group: [...byGroup, carried] }) });
    renderApp("/dashboard?tab=compare");
    await userEvent.click(await screen.findByRole("button", { name: "همهٔ گروه‌ها" }));
    const table = screen.getByRole("table", { name: "ساعت کار گروه‌ها به تفکیک" });
    expect(within(table).getAllByRole("row").at(-1)!.firstChild).toHaveTextContent("قدیمی");
  });

  it("is not offered to an EXPERT of one group", async () => {
    const m = mockFetch(routes(expert()));
    renderApp("/dashboard?tab=compare");
    await figure("تعداد خرابی");
    expect(screen.queryByRole("tab", { name: "مقایسهٔ گروه‌ها" })).not.toBeInTheDocument();
    expect(m.count("GET /kpi/labor")).toBe(0);
  });
});

describe("display helpers", () => {
  it("formats figures and Jalali input", () => {
    expect(hoursText(null)).toBe("—");
    expect(hoursText(45)).toBe("۴۵ دقیقه");
    expect(percentText(0.9999)).toBe("۹۹٫۹٪");
    expect(percentText(1)).toBe("۱۰۰٪");
    expect(percentText(1, true)).toBe("۹۹٫۹٪"); // downtime lost in the server's rounding
    expect(apiDay("۱۴۰۵/۱۰/۱۲")).toBe("2027-01-02");
    expect(apiDay("1405/07/31")).toBeNull();
    expect(defaultRange(new Date("2027-01-02T09:00:00Z"))).toEqual({ from: "1405/05/01", to: "1405/10/12" });
    expect(defaultRange(new Date("2026-04-05T09:00:00Z")).from).toBe("1404/08/01");
  });
});
