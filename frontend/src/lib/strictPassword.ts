// Mirror of the server's stricter own-password rule for MANAGEMENT and AUDITOR (backend `password_policy.py`).
// The server stays authoritative: this only tells the person what is needed before they submit. A configured
// minimum length above 10 cannot be read here (every other endpoint is closed while a password change is pending),
// so it still comes back from the server as `too_short`.
export const STRICT_MIN_LENGTH = 10;

export const needsStrictPassword = (roleCode: string | null | undefined) => roleCode === "MANAGEMENT" || roleCode === "AUDITOR";

/** Error codes in the same vocabulary as the server's `password_policy` answer. */
export function strictPasswordProblems(password: string): string[] {
  const problems: string[] = [];
  if (password.length < STRICT_MIN_LENGTH) problems.push("too_short");
  if (!/\p{Lu}/u.test(password)) problems.push("needs_upper");
  if (!/\p{Ll}/u.test(password)) problems.push("needs_lower");
  if (!/\p{Nd}/u.test(password)) problems.push("needs_digit");
  if (!/[^\p{L}\p{N}\s]/u.test(password)) problems.push("needs_symbol");
  return problems;
}
