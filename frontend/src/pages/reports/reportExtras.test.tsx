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
  it("has the stop status and chips, and no people unless asked", () => {
    const text = reportText(base, false);
    expect(text).toContain("گزارش 05-ELV-015 (خرابی)");
    expect(text).toContain("وضعیت: رفع شد\nعلت: برق\nاقدام: تعویض");
    expect(text).toContain(" تا ");
    expect(text).not.toContain("امید");
    expect(reportText(base, true)).toContain("- امید: ۳۰ دقیقه");
  });

  it("gives a restricted viewer no end time and only his own row, labelled as his", () => {
    const r = { ...base, ended_at: null, participants_complete: false, participants: [base.participants[0]] };
    const text = reportText(r, true);
    expect(text).not.toContain(" تا ");
    expect(text).toContain("ساعت کار من:");
    expect(text).not.toContain("امید");
  });

  it("the dialog starts without people, warns about colleagues and copies what it shows", async () => {
    const user = userEvent.setup();
    const write = vi.spyOn(navigator.clipboard, "writeText");
    render(<CopyReportButton report={base} />);
    await user.click(screen.getByRole("button", { name: "کپی متن" }));
    expect(screen.queryByText(/نام و ساعت همکاران/)).not.toBeInTheDocument();
    await user.click(screen.getByRole("checkbox"));
    expect(screen.getByText(/نام و ساعت همکاران/)).toBeInTheDocument();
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
