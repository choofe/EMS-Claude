import { useState } from "react";
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { NON_ENGLISH_WARNING, PasswordField } from "./PasswordField";

function Harness() {
  const [v, setV] = useState("");
  return <PasswordField label="رمز" value={v} onChange={(e) => setV(e.target.value)} />;
}

describe("PasswordField", () => {
  it("is hidden by default and the eye button shows and hides the typed value", async () => {
    render(<Harness />);
    const input = screen.getByLabelText("رمز");
    expect(input).toHaveAttribute("type", "password");
    await userEvent.click(screen.getByRole("button", { name: "نمایش رمز عبور" }));
    expect(input).toHaveAttribute("type", "text");
    await userEvent.click(screen.getByRole("button", { name: "پنهان کردن رمز عبور" }));
    expect(input).toHaveAttribute("type", "password");
  });

  it("warns, without blocking or changing the value, when a non-English character is typed", async () => {
    render(<Harness />);
    const input = screen.getByLabelText("رمز");
    await userEvent.type(input, "abc123!");
    expect(screen.queryByText(NON_ENGLISH_WARNING)).not.toBeInTheDocument();
    await userEvent.type(input, "ش");
    expect(screen.getByText(NON_ENGLISH_WARNING)).toBeInTheDocument();
    expect(input).toHaveValue("abc123!ش");
  });
});
