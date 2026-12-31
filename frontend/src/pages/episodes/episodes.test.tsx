import { afterEach, beforeEach, describe, expect, it } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Link, Route, Routes } from "react-router-dom";
import userEvent from "@testing-library/user-event";
import { json, makeUser, mockFetch, renderApp, resetClientState, tokenBody } from "../../test/utils";
import { AuthProvider } from "../../auth/AuthProvider";
import { EpisodeDetailPage } from "./EpisodeDetailPage";
import { EquipmentFailureCard } from "./EquipmentFailureCard";
import type { EpisodeSummary, EquipmentFailureState, ReportDetail, StoppedItem, SummaryReport } from "../../api/types";

beforeEach(() => resetClientState());
afterEach(() => resetClientState());

const ts = "2026-03-20T10:00:00Z";
const grp = { id: 1, code: "ELV", name: "آسانسور" };
const eq = { id: 5, code: "ELV-5" };
const base = {
  event_datetime: ts, ended_at: null, time_unknown: false, restricted: false, created_at: ts, group: grp,
  report_type: { id: 1, code: "FAILURE", name_fa: "خرابی", is_failure: true, kind: "FAILURE" }, equipment: eq, is_general: false,
  creator: { id: 2, full_name: "علی رضایی" }, description_summary: "خلاصه", is_locked: false, my_minutes: null, total_minutes: null, people_count: null,
};
const rep = (o: Partial<SummaryReport>): SummaryReport => ({ id: 1, report_number: "05-ELV-001", episode_role: "OPEN", ...base, ...o });
const episode = (o: Partial<EpisodeSummary> = {}): EpisodeSummary => ({
  id: 9, equipment: eq, group: grp, started_at: ts, ended_at: null, is_open: true, start_entered_at_restore: false, downtime_minutes: 0, operating_day_minutes: 960,
  downtime_so_far_minutes: 150, causes: [{ item_id: 1, name: "خرابی قطعه", text: null }, { item_id: null, name: null, text: "سایر مورد" }],
  actions: [], reports: [], reports_complete: true, my_minutes_total: 0, person_minutes_total: null, ...o,
});
const routes = (role: string) => ({
  "POST /auth/refresh": () => json(200, tokenBody(makeUser({ role_code: role, username: role.toLowerCase() }))),
  "GET /reports/columns": () => json(200, [{ key: "report_number", label_fa: "شماره گزارش", default_visible: true, sortable: false }]),
  "GET /report-types": () => json(200, []),
  "GET /groups": () => json(200, { items: [], total: 0, limit: 100, offset: 0 }),
});

describe("stopped equipment page", () => {
  it("lists open episodes with the time so far and links to the episode", async () => {
    const item: StoppedItem = { id: 9, equipment: eq, group: grp, started_at: ts, start_entered_at_restore: false, downtime_so_far_minutes: 150, operating_day_minutes: 960, causes: episode().causes, opening_report: null };
    mockFetch({ ...routes("USER"), "GET /failure-summary/stopped": () => json(200, [item]) });
    renderApp("/stopped");
    expect(await screen.findByText("ELV-5")).toBeInTheDocument();
    expect(screen.getByText(/تا اکنون ۲ ساعت/)).toBeInTheDocument();
    expect(screen.getByText("خرابی قطعه")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "مشاهده" })).toHaveAttribute("href", "/episodes/9");
  });

  it("says so when nothing is stopped", async () => {
    mockFetch({ ...routes("USER"), "GET /failure-summary/stopped": () => json(200, []) });
    renderApp("/stopped");
    expect(await screen.findByText("توقف فعالی برای نمایش به شما وجود ندارد.")).toBeInTheDocument();
  });
});

describe("episode detail", () => {
  const restricted = rep({ id: 2, report_number: "05-ELV-002", episode_role: "RESTORE", restricted: true, created_at: null, ended_at: null, is_locked: null });
  const own = rep({ id: 1, report_number: "05-ELV-001", episode_role: "OPEN" });
  const detail = (): ReportDetail => ({ ...restricted, description: "شرح همکار", locked_at: null, participants: [{ user_id: 1, full_name: "من", minutes: 45, is_me: true }], participants_complete: false });

  it("a USER sees only start and creator per report, opens a colleague's report as a description-only dialog with his own minutes, and sees no total", async () => {
    const m = mockFetch({
      ...routes("USER"), "GET /failure-summary/episodes/9": () => json(200, episode({ reports: [own, restricted], reports_complete: false })),
      "GET /reports/2": () => json(200, detail()),
    });
    renderApp("/episodes/9");
    expect(await screen.findByText("05-ELV-002")).toBeInTheDocument();
    expect(screen.queryByText("جمع ساعت کار")).not.toBeInTheDocument();
    expect(screen.getByText("برخی گزارش‌های این توقف برای شما قابل نمایش نیست.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "05-ELV-001" })).toHaveAttribute("href", "/reports/1");   // his own report: the full page
    await userEvent.click(screen.getByRole("button", { name: "05-ELV-002" }));
    const dlg = await screen.findByRole("dialog");
    expect(within(dlg).getByText("شرح همکار")).toBeInTheDocument();
    expect(within(dlg).getByText(/برای شما ۴۵ دقیقه کار در این گزارش ثبت شده است/)).toBeInTheDocument();
    expect(m.calls.filter((c) => c.path === "/reports/2")).toHaveLength(1);
  });

  it("no footnote when he did not take part; the main chip is marked", async () => {
    mockFetch({
      ...routes("USER"), "GET /failure-summary/episodes/9": () => json(200, episode({ reports: [restricted] })),
      "GET /reports/2": () => json(200, { ...detail(), participants: [] }),
    });
    renderApp("/episodes/9");
    await userEvent.click(await screen.findByRole("button", { name: "05-ELV-002" }));
    expect(await screen.findByText("شرح همکار")).toBeInTheDocument();
    expect(screen.queryByText(/برای شما/)).not.toBeInTheDocument();
    expect(screen.getByTitle("عامل اصلی")).toHaveTextContent("خرابی قطعه");
  });

  it("offers a request on a colleague's report in its dialog only when the server allows one", async () => {
    mockFetch({
      ...routes("USER"), "GET /failure-summary/episodes/9": () => json(200, episode({ reports: [restricted] })),
      "GET /reports/2": () => json(200, { ...detail(), can_request: true }),
    });
    renderApp("/episodes/9");
    await userEvent.click(await screen.findByRole("button", { name: "05-ELV-002" }));
    expect(await screen.findByRole("link", { name: "درخواست قطعه روی این گزارش" })).toHaveAttribute("href", "/reports/new?source=2");
  });

  it("shows the stop's requests added up by listed part, with free lines apart", async () => {
    const listed = (quantity: number) => ({ part_id: 7, name: "فیوز", unit_id: 1, unit_name: "عدد", quantity, note: null });
    const free = { part_id: null, name: "بست", unit_id: 1, unit_name: "عدد", quantity: 4, note: null };
    const ask = (id: number, part_lines: (typeof free | ReturnType<typeof listed>)[], followup_done = false) =>
      ({ id, report_number: `05-ELV-0${id}`, followup_done, creator: { id: 3, full_name: "سارا" }, part_lines });
    mockFetch({
      ...routes("USER"), "GET /failure-summary/episodes/9": () => json(200, episode({ reports: [rep({ id: 20, episode_role: "REQUEST" })] })),
      "GET /failure-summary/episodes/9/requests": () => json(200, [ask(20, [listed(2), free]), ask(21, [listed(0.1), free], true), ask(22, [listed(0.2)])]),
    });
    renderApp("/episodes/9");
    await userEvent.click(await screen.findByRole("button", { name: "دیدن درخواست‌های قطعه (۱)" }));
    const dlg = await screen.findByRole("dialog");
    expect(await within(dlg).findByText(/فیوز: ۲\.۳ عدد/)).toHaveTextContent("در ۳ درخواست، ۱ مورد پیگیری‌شده");
    expect(within(dlg).getAllByText(/بست: ۴ عدد/)).toHaveLength(2);
  });

  it("a colleague's failure report offers a request only when reached through the stop page", async () => {
    const full = (): ReportDetail => ({ ...detail(), ...own, restricted: false, can_request: true, participants: [], failure: { role: "OPEN", episode_id: 9, causes: [], actions: [] } });
    mockFetch({ ...routes("EXPERT"), "GET /failure-summary/episodes/9": () => json(200, episode({ reports: [own] })), "GET /reports/1": () => json(200, full()) });
    const direct = renderApp("/reports/1");
    expect(await screen.findByRole("link", { name: "صفحهٔ توقف" })).toHaveAttribute("href", "/episodes/9");
    expect(screen.queryByRole("link", { name: "درخواست قطعه" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("link", { name: "صفحهٔ توقف" }));
    await userEvent.click(await screen.findByRole("link", { name: "05-ELV-001" }));
    expect(await screen.findByRole("link", { name: "درخواست قطعه" })).toHaveAttribute("href", "/reports/new?source=1");
    direct.unmount?.();
  });

  it("keeps the request button on a colleague's failure report when its stop is hidden from the viewer", async () => {
    const hidden: ReportDetail = { ...detail(), ...own, restricted: false, can_request: true, participants: [], failure: { role: "SESSION", episode_id: null, causes: [], actions: [] } };
    mockFetch({ ...routes("EXPERT"), "GET /reports/1": () => json(200, hidden) });
    renderApp("/reports/1");
    expect(await screen.findByRole("link", { name: "درخواست قطعه" })).toHaveAttribute("href", "/reports/new?source=1");
    expect(screen.queryByRole("link", { name: "صفحهٔ توقف" })).not.toBeInTheDocument();
  });

  it("marks a report for checking only when the server sends an overlap", async () => {
    const later = rep({ id: 3, report_number: "05-ELV-003", episode_role: "SESSION", overlaps_with: [{ id: 1, report_number: "05-ELV-001" }] });
    mockFetch({ ...routes("EXPERT"), "GET /failure-summary/episodes/9": () => json(200, episode({ reports: [rep({ overlaps_with: [] }), later, restricted] })) });
    renderApp("/episodes/9");
    const marks = await screen.findAllByRole("button", { name: "اخطار هم‌پوشانی زمان" });
    expect(marks).toHaveLength(1);
    expect(marks[0].closest("tr")).toHaveTextContent("05-ELV-003");
    const text = "برای بررسی: زمان این گزارش با گزارش 05-ELV-001 هم‌پوشانی دارد.";
    expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();
    await userEvent.click(marks[0]);
    expect(await screen.findByRole("tooltip")).toHaveTextContent(text);
    await userEvent.click(document.body);
    await waitFor(() => expect(screen.queryByRole("tooltip")).not.toBeInTheDocument());
    await userEvent.hover(marks[0]);
    expect(await screen.findByRole("tooltip")).toHaveTextContent(text);
  });

  it("shows the total labor only when the server sends it", async () => {
    mockFetch({ ...routes("EXPERT"), "GET /failure-summary/episodes/9": () => json(200, episode({ reports: [own], person_minutes_total: 150 })) });
    renderApp("/episodes/9");
    expect(await screen.findByText("جمع ساعت کار")).toBeInTheDocument();
    expect(screen.getByText("۲ ساعت و ۳۰ دقیقه")).toBeInTheDocument();
  });

  it("a missing or forbidden episode is an error, not a blank page", async () => {
    mockFetch({ ...routes("USER"), "GET /failure-summary/episodes/9": () => json(404, { detail: "episode_not_found" }) });
    renderApp("/episodes/9");
    expect(await screen.findByText("توقف پیدا نشد یا اجازهٔ دیدن آن را ندارید.")).toBeInTheDocument();   // localized, not «خطا (episode_not_found)»
  });

  it("a failed reload of the same episode never shows its earlier details as current", async () => {
    let calls9 = 0;
    mockFetch({
      "GET /failure-summary/episodes/9": () => (++calls9 === 1 ? json(200, episode({ reports: [] })) : json(500, { detail: "boom" })),
      "GET /failure-summary/episodes/10": () => json(500, { detail: "boom" }),
    });
    render(
      <AuthProvider><MemoryRouter initialEntries={["/episodes/9"]}>
        <Routes><Route path="/episodes/:id" element={<><EpisodeDetailPage /><Link to="/episodes/10">to10</Link><Link to="/episodes/9">to9</Link></>} /></Routes>
      </MemoryRouter></AuthProvider>,
    );
    expect(await screen.findByText("شروع توقف")).toBeInTheDocument();   // loaded once: `useLoad` now holds it as `data`
    await userEvent.click(screen.getByText("to10"));
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    await userEvent.click(screen.getByText("to9"));                        // same id as the held data, but this load fails
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.queryByText("شروع توقف")).not.toBeInTheDocument();
  });

  it("closes the report dialog when the route moves to another episode (the selection belongs to the episode that supplied it)", async () => {
    const m = mockFetch({
      "GET /failure-summary/episodes/9": () => json(200, episode({ reports: [restricted] })),
      "GET /failure-summary/episodes/10": () => json(200, episode({ id: 10, reports: [] })),
      "GET /reports/2": () => json(200, detail()),
    });
    render(
      <AuthProvider><MemoryRouter initialEntries={["/episodes/9"]}>
        <Routes><Route path="/episodes/:id" element={<><EpisodeDetailPage /><Link to="/episodes/10">next</Link></>} /></Routes>
      </MemoryRouter></AuthProvider>,
    );
    await userEvent.click(await screen.findByRole("button", { name: "05-ELV-002" }));
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");   // keep the selection state but let the link be clicked: the dialog is modal
    await userEvent.click(await screen.findByRole("button", { name: "05-ELV-002" }));
    await screen.findByRole("dialog");
    await userEvent.click(screen.getByText("next", { exact: false }), { pointerEventsCheck: 0 });
    expect(await screen.findByText("گزارشی برای نمایش نیست.")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(m.calls.filter((c) => c.path === "/reports/2")).toHaveLength(2);   // no third read: nothing reopened it
  });
});

describe("stopped list limit", () => {
  it("asks for the supported maximum and warns when the answer reaches it", async () => {
    const one: StoppedItem = { id: 1, equipment: eq, group: grp, started_at: ts, start_entered_at_restore: false, downtime_so_far_minutes: 5, operating_day_minutes: 960, causes: [], opening_report: null };
    const m = mockFetch({ ...routes("USER"), "GET /failure-summary/stopped": () => json(200, Array.from({ length: 200 }, (_, i) => ({ ...one, id: i + 1 }))) });
    renderApp("/stopped");
    expect(await screen.findByText(/فقط قدیمی‌ترین ۲۰۰ توقف|فقط قدیمی‌ترین 200 توقف/)).toBeInTheDocument();
    expect(m.calls.find((c) => c.path === "/failure-summary/stopped")?.query.get("limit")).toBe("200");
  });
});

describe("equipment page: state, stops, history", () => {
  it("never shows another equipment's state under the new one while it loads", async () => {
    const ok = (id: number, code: string, st: "OK" | "STOPPED") => ({ equipment: { id, code }, state: st, open_episode: null, recent_closed: [], report_count: 0, closed_count: 0 });
    let release: (r: Response) => void = () => {};
    mockFetch({
      "GET /failure-summary/equipment/5": () => json(200, ok(5, "ELV-5", "STOPPED")),
      "GET /failure-summary/equipment/6": () => new Promise<Response>((r) => { release = r; }),
    });
    const ui = (id: number) => <MemoryRouter><EquipmentFailureCard equipmentId={id} /></MemoryRouter>;
    const { rerender } = render(ui(5));
    expect(await screen.findByText("متوقف")).toBeInTheDocument();
    rerender(ui(6));
    expect(screen.queryByLabelText("وضعیت خرابی تجهیز")).not.toBeInTheDocument();
    release(json(200, ok(6, "ELV-6", "OK")));
    expect(await screen.findByText("در حال کار")).toBeInTheDocument();
  });

  const state = (o: Partial<EquipmentFailureState>): EquipmentFailureState => ({ equipment: eq, state: "OK", open_episode: null, recent_closed: [], report_count: 0, closed_count: 0, ...o });
  const list = {
    "GET /reports": () => json(200, { items: [], next_cursor: null, other_group_reports_may_exist: false }),
    "GET /equipment/5": () => json(200, { id: 5, equipment_code: "ELV-5", group_id: 1, group_code: "ELV", group_name: "آسانسور", description: "آسانسور شمالی", is_active: true, is_stopped: true, created_at: ts, updated_at: ts }),
  };

  it("shows the stop so far with a link, and the last closed episodes", async () => {
    mockFetch({
      ...routes("EXPERT"), ...list,
      "GET /failure-summary/equipment/5": () => json(200, state({ state: "STOPPED", open_episode: episode(), recent_closed: [episode({ id: 3, is_open: false, ended_at: ts, downtime_minutes: 60, downtime_so_far_minutes: null, reports: null })] })),
    });
    renderApp("/equipment/5");
    const card = await screen.findByLabelText("وضعیت خرابی تجهیز");
    expect(within(card).getByText("متوقف")).toBeInTheDocument();
    expect(within(card).getByText("ELV-5")).toBeInTheDocument();   // the card names the equipment itself
    expect(within(card).getByRole("link", { name: "جزئیات توقف" })).toHaveAttribute("href", "/episodes/9");
    expect(within(card).getByText(/توقف در ساعت کاری: ۱ ساعت$/)).toBeInTheDocument();
  });

  it("shows the counts and says «last 5» only when there are more closed stops", async () => {
    const closed = episode({ id: 3, is_open: false, ended_at: ts, reports: null });
    mockFetch({ ...routes("EXPERT"), ...list, "GET /failure-summary/equipment/5": () => json(200, state({ report_count: 12, closed_count: 7, recent_closed: [closed] })) });
    renderApp("/reports?equipment_id=5&equipment=ELV-5");   // the old address leads to the equipment page
    expect(await screen.findByText("کل گزارش‌ها: ۱۲")).toBeInTheDocument();
    expect(screen.getByText("توقف‌های بسته‌شده: ۷")).toBeInTheDocument();
    expect(screen.getByText("۱ توقف آخر")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "تجهیز ELV-5" })).toBeInTheDocument();
    expect(screen.getByText("فعال")).toBeInTheDocument();
    expect(screen.queryByLabelText("کد تجهیز")).not.toBeInTheDocument();
    expect(within(screen.getByRole("heading", { name: "تجهیز ELV-5" }).parentElement!).getByRole("link", { name: "ثبت گزارش" })).toHaveAttribute("href", "/reports/new");
  });

  it("an equipment the viewer may no longer read keeps its history", async () => {
    const m = mockFetch({ ...routes("USER"), ...list, "GET /equipment/5": () => json(404, { detail: "equipment_not_found" }), "GET /failure-summary/equipment/5": () => json(404, { detail: "equipment_not_found" }) });
    renderApp("/equipment/5");
    expect(await screen.findByText("مشخصات این تجهیز برای شما قابل نمایش نیست.")).toBeInTheDocument();
    expect(await screen.findByText("گزارشی پیدا نشد.")).toBeInTheDocument();
    expect(m.calls.find((c) => c.path === "/reports")?.query.get("equipment_id")).toBe("5");
  });

  it("a hidden open episode is stated, never invented", async () => {
    mockFetch({ ...routes("USER"), ...list, "GET /failure-summary/equipment/5": () => json(200, state({ state: "STOPPED" })) });
    renderApp("/equipment/5");
    expect(await screen.findByText("جزئیات این توقف برای شما قابل نمایش نیست.")).toBeInTheDocument();
  });

  it("a failing summary does not break the history", async () => {
    mockFetch({ ...routes("USER"), ...list, "GET /failure-summary/equipment/5": () => json(404, { detail: "equipment_not_found" }) });
    renderApp("/equipment/5");
    expect(await screen.findByText("گزارشی پیدا نشد.")).toBeInTheDocument();
    expect(screen.queryByLabelText("وضعیت خرابی تجهیز")).not.toBeInTheDocument();
  });
});

describe("filing from a running stop", () => {
  const name = "افزودن گزارش فعالیت/رفع";
  it("is offered on an open episode to those who may file, not to an AUDITOR or on a closed one", async () => {
    mockFetch({ ...routes("USER"), "GET /failure-summary/episodes/9": () => json(200, episode()) });
    renderApp("/episodes/9");
    expect(await screen.findByRole("link", { name })).toHaveAttribute("href", "/reports/new?stopped_equipment=5");
  });
  it.each([["AUDITOR", true], ["USER", false]])("no button for %s (open: %s)", async (role, open) => {
    mockFetch({ ...routes(role), "GET /failure-summary/episodes/9": () => json(200, episode({ is_open: open, ended_at: open ? null : ts })) });
    renderApp("/episodes/9");
    expect(await screen.findByText("گزارش‌های این توقف")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name })).not.toBeInTheDocument();
  });
});

it("the equipment card offers the same button only when the viewer may file", async () => {
  const state: EquipmentFailureState = { equipment: eq, state: "STOPPED", open_episode: episode(), recent_closed: [], report_count: 1, closed_count: 0 };
  mockFetch({ "GET /failure-summary/equipment/5": () => json(200, state) });
  const { rerender } = render(<MemoryRouter><EquipmentFailureCard equipmentId={5} canFile /></MemoryRouter>);
  expect(await screen.findByRole("link", { name: "افزودن گزارش فعالیت/رفع" })).toHaveAttribute("href", "/reports/new?stopped_equipment=5");
  rerender(<MemoryRouter><EquipmentFailureCard equipmentId={5} /></MemoryRouter>);
  expect(screen.queryByRole("link", { name: "افزودن گزارش فعالیت/رفع" })).not.toBeInTheDocument();
});

describe("cause editing on a stop", () => {
  const list = [{ id: 1, name: "خرابی قطعه", group_id: null, is_active: true }, { id: 2, name: "نشتی", group_id: null, is_active: true }];
  const page = (extra: Parameters<typeof mockFetch>[0], o: Partial<EpisodeSummary> = { can_edit_causes: true }) => mockFetch({
    ...routes("EXPERT"), "GET /failure-summary/episodes/9": () => json(200, episode({ causes: [{ item_id: 1, name: "خرابی قطعه", text: null }], ...o })),
    "GET /failure-types": () => json(200, list), ...extra,
  });
  const change = async () => {
    await userEvent.click(await screen.findByRole("button", { name: "تغییر عامل" }));
    const dlg = await screen.findByRole("dialog");
    await userEvent.click(await within(dlg).findByRole("button", { name: "+ نشتی" }));
    return dlg;
  };

  it("offers the change only when the server allows it", async () => {
    page({}, { can_edit_causes: false });
    renderApp("/episodes/9");
    expect(await screen.findByText("خرابی قطعه")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "تغییر عامل" })).not.toBeInTheDocument();
  });

  it("sends the new causes with the ones seen, then reloads", async () => {
    const m = page({ "PUT /failure-episodes/9/causes": () => json(200, { causes: [] }) });
    renderApp("/episodes/9");
    const dlg = await change();
    await userEvent.click(within(dlg).getByRole("button", { name: "ذخیره" }));
    await waitFor(() => expect(m.count("GET /failure-summary/episodes/9")).toBe(2));
    expect(m.calls.find((c) => c.method === "PUT")?.body).toEqual({ causes: [{ item_id: 1 }, { item_id: 2 }], expected_causes: [{ item_id: 1 }] });
  });

  it("a stale view is told and can read the stop again", async () => {
    const m = page({ "PUT /failure-episodes/9/causes": () => json(409, { detail: "failure_causes_changed" }) });
    renderApp("/episodes/9");
    const dlg = await change();
    await userEvent.click(within(dlg).getByRole("button", { name: "ذخیره" }));
    expect(await within(dlg).findByText(/هم‌زمان تغییر کرده است/)).toBeInTheDocument();
    expect(within(dlg).getByRole("button", { name: "ذخیره" })).toBeDisabled();
    await userEvent.click(within(dlg).getByRole("button", { name: "دریافت دوباره" }));
    await waitFor(() => expect(m.count("GET /failure-summary/episodes/9")).toBe(2));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("a network failure keeps the choice for another try, and the picker is locked while saving", async () => {
    let fail: (e: Error) => void = () => {};
    page({ "PUT /failure-episodes/9/causes": () => new Promise<Response>((_, reject) => { fail = reject; }) });
    renderApp("/episodes/9");
    const dlg = await change();
    await userEvent.click(within(dlg).getByRole("button", { name: "ذخیره" }));
    expect(within(dlg).getByRole("textbox", { name: "سایر عامل خرابی" })).toBeDisabled();
    fail(new TypeError("offline"));
    await waitFor(() => expect(within(dlg).getByRole("button", { name: "ذخیره" })).toBeEnabled());
    expect(within(dlg).getByRole("textbox", { name: "سایر عامل خرابی" })).toBeEnabled();
    expect(within(dlg).queryByRole("button", { name: "دریافت دوباره" })).not.toBeInTheDocument();
  });

  it("offers only the items the stop accepts after an equipment move", async () => {
    page({ "GET /failure-types": () => json(200, [...list, { id: 3, name: "مورد گروه", group_id: 4, is_active: true }]) },
      { can_edit_causes: true, cause_group_id: null });
    renderApp("/episodes/9");
    await userEvent.click(await screen.findByRole("button", { name: "تغییر عامل" }));
    const dlg = await screen.findByRole("dialog");
    expect(await within(dlg).findByRole("button", { name: "+ نشتی" })).toBeInTheDocument();
    expect(within(dlg).queryByRole("button", { name: "+ مورد گروه" })).not.toBeInTheDocument();
  });
});
