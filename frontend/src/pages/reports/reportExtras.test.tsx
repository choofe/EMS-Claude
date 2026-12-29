import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReportDetail } from "../../api/types";
import { FailureHelp } from "../report/FailureHelp";
import { CopyReportButton } from "./CopyReportButton";
import { reportText } from "./reportText";

const base: ReportDetail = {
  id: 1, report_number: "05-ELV-015", event_datetime: "2026-03-20T10:00:00Z", ended_at: "2026-03-20T12:00:00Z", time_unknown: false,
  restricted: false, created_at: "2026-03-20T12:00:00Z", group: { id: 1, code: "ELV", name: "آسانسور" },
  report_type: { id: 5, code: "FAILURE", name_fa: "خرابی", is_failure: true, kind: "FAILURE" }, equipment: { id: 10, code: "ELV-001" }, is_general: false,
  creator: { id: 2, full_name: "علی رضایی" }, description_summary: "فیوز", is_locked: false, my_minutes: 90, total_minutes: 90, people_count: 2,
  description: "تعویض فیوز", locked_at: null, participants_complete: true,
  participants: [{ user_id: 2, full_name: "علی رضایی", minutes: 90, is_me: true }, { user_id: 3, full_name: "امید", minutes: 30, is_me: false }],
  failure: { role: "RESTORE", causes: [{ item_id: 1, name: "برق", text: null }], actions: [{ item_id: null, name: null, text: "تعویض" }] },
};

describe("report text", () => {
  it("is the fixed format: start and duration, no number, type, chips or people unless asked", () => {
    const lines = reportText(base, false).split("\n");
    expect(lines).toEqual([expect.stringMatching(/^تاریخ ساعت: .+، شروع .+، مدت ۲ ساعت$/), "کد تجهیز: ELV-001", "شرح فعالیت: تعویض فیوز", "وضعیت تجهیز بعد از کار: رفع شد"]);
    expect(reportText(base, true)).toContain("ساعت و نفرات:\n- علی رضایی: ۱ ساعت و ۳۰ دقیقه");
    expect(reportText({ ...base, ended_at: "2026-03-20T11:30:00Z" }, false)).toContain("مدت ۱/۵ ساعت");
  });

  it("gives a restricted viewer no duration and only his own row, labelled as his", () => {
    const r = { ...base, ended_at: null, participants_complete: false, participants: [base.participants[0]] };
    const text = reportText(r, true);
    expect(text).not.toContain("مدت");
    expect(text).toContain("ساعت کار من:");
    expect(text).not.toContain("امید");
  });

  it("lists consumed parts, then what waiting requests ask, unsummed and named when there are several", () => {
    const line = (quantity: number) => ({ part_id: 1, name: "فیوز", unit_id: 1, unit_name: "عدد", quantity, note: "محرمانه" });
    const ask = (id: number, name: string, quantity: number, followup_done = false) => ({
      id, report_number: `05-ELV-0${id}`, followup_done, creator: { id, full_name: name }, event_datetime: base.event_datetime, part_lines: [line(quantity)],
    });
    const r = { ...base, part_lines: [line(1)], requests: [ask(20, "سارا", 2), ask(21, "امید", 3), ask(22, "نادر", 9, true)] };
    const text = reportText(r, false);
    expect(text).toContain("قطعات مصرفی:\n- فیوز: ۱ عدد\nوضعیت تجهیز بعد از کار: رفع شد\nقطعات درخواستی:\nسارا:\n- فیوز: ۲ عدد\nامید:\n- فیوز: ۳ عدد");
    expect(text).not.toContain("نادر");
    expect(text).not.toContain("05-ELV");
    expect(text).not.toContain("محرمانه");
    expect(reportText({ ...r, requests: [ask(20, "سارا", 2)] }, false)).not.toContain("سارا");
  });

  it("the dialog starts without people and copies what it shows", async () => {
    const user = userEvent.setup();
    const write = vi.spyOn(navigator.clipboard, "writeText");
    render(<CopyReportButton report={base} />);
    await user.click(screen.getByRole("button", { name: "کپی متن" }));
    await user.click(screen.getByRole("checkbox"));
    await user.click(screen.getByRole("button", { name: "کپی" }));
    expect(write).toHaveBeenCalledWith(reportText(base, true));
    expect(await screen.findByText("کپی شد.")).toBeInTheDocument();
  });

  it("the help shows the four situations", async () => {
    render(<FailureHelp />);
    await userEvent.click(screen.getByRole("button", { name: "راهنمای وضعیت تجهیز" }));
    expect(screen.getAllByRole("row")).toHaveLength(5);
  });
});
