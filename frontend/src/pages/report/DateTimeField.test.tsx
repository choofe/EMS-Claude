import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { DateTimeField } from "./DateTimeField";

function Box() {
  const [v, setV] = useState({ dateText: "1405/10/08", timeText: "" });
  return <DateTimeField {...v} onChange={setV} />;
}

describe("DateTimeField", () => {
  it("shows how a typed time was read once the box is left", () => {
    render(<Box />);
    const time = screen.getByLabelText("ساعت رویداد") as HTMLInputElement;
    fireEvent.change(time, { target: { value: "10/5" } });
    expect(time.value).toBe("10/5"); // never rewritten while typing
    fireEvent.blur(time);
    expect(time.value).toBe("10:30");
    expect(time.getAttribute("inputmode")).toBe("decimal"); // a keypad with a separator key
  });
});
