import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { sessionVisible, type FormState } from "./reportForm";
import { StoppedMonitoringDialog } from "./StoppedMonitoringDialog";

describe("the stopped-equipment warning", () => {
  it("defaults to «بازگشت», says where the hours go and files only on «ادامه ثبت»", async () => {
    const onBack = vi.fn(), onContinue = vi.fn();
    render(<StoppedMonitoringDialog onBack={onBack} onContinue={onContinue} />);
    expect(screen.getByRole("button", { name: "بازگشت" })).toHaveFocus();
    expect(screen.getByText(/در ساعت پایش ثبت می‌شود/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "ادامه ثبت" }));
    expect(onContinue).toHaveBeenCalledOnce();
    expect(onBack).not.toHaveBeenCalled();
  });
});

describe("a server-dated type", () => {
  it("has no end-of-work time", () => {
    expect(sessionVisible({ kind: "TOPIC", labor_mode: "OPTIONAL" } as never, {} as FormState)).toBe(false);
  });
});
