import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import type { ReportDetail } from "../../api/types";
import { LinkedReports } from "./LinkedReports";

describe("linked reports", () => {
  it("shows both directions with requester, date and what was asked", () => {
    const report = {
      source: { id: 1, report_number: "05-ELV-001" },
      requests: [{ id: 2, report_number: "05-ELV-002", followup_done: true, creator: { id: 3, full_name: "سارا" }, event_datetime: "2026-03-20T04:30:00Z",
        part_lines: [{ part_id: 1, name: "فیوز", unit_id: 4, unit_name: "عدد", quantity: 2, note: null }] }],
    } as unknown as ReportDetail;
    render(<MemoryRouter><LinkedReports report={report} /></MemoryRouter>);
    expect(screen.getByRole("link", { name: "05-ELV-001" })).toHaveAttribute("href", "/reports/1");
    expect(screen.getByRole("link", { name: "05-ELV-002" })).toHaveAttribute("href", "/reports/2");
    expect(screen.getByText(/سارا · .+ · پیگیری شد/)).toBeInTheDocument();
    expect(screen.getByText("فیوز: ۲ عدد")).toBeInTheDocument();
  });
});
