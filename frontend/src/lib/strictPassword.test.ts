import { describe, expect, it } from "vitest";
import { needsStrictPassword, strictPasswordProblems } from "./strictPassword";

describe("strictPasswordProblems", () => {
  it("accepts a password with all four classes and ten characters", () => expect(strictPasswordProblems("Aa1!aaaaaa")).toEqual([]));
  it("names every missing class", () => {
    expect(strictPasswordProblems("aaaaaaaaaa")).toEqual(["needs_upper", "needs_digit", "needs_symbol"]);
    expect(strictPasswordProblems("AAAAAAAAAA")).toEqual(["needs_lower", "needs_digit", "needs_symbol"]);
  });
  it("needs ten characters", () => expect(strictPasswordProblems("Aa1!aaaaa")).toEqual(["too_short"]));
  it("does not count a space as a symbol", () => expect(strictPasswordProblems("Aa1 aaaaaaa")).toEqual(["needs_symbol"]));
});

describe("needsStrictPassword", () => {
  it("is for MANAGEMENT and AUDITOR only", () => {
    expect(["MANAGEMENT", "AUDITOR"].every(needsStrictPassword)).toBe(true);
    expect(["USER", "EXPERT", null, undefined].some(needsStrictPassword)).toBe(false);
  });
});
