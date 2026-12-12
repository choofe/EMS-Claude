/** Reasons the backend requires when a personnel code or a username is CHANGED (they are recorded in the audit log). */
export interface ReasonOption { value: string; label: string }

export const CODE_REASONS: ReasonOption[] = [
  { value: "TYPO", label: "اشتباه تایپی" },
  { value: "UNIT_CHANGE", label: "تغییر واحد" },
  { value: "REHIRE", label: "استخدام مجدد" },
  { value: "ORG_WIDE_CHANGE", label: "تغییر کدگذاری در کل سازمان" },
  { value: "OTHER", label: "سایر" },
];

export const USERNAME_REASONS: ReasonOption[] = [
  { value: "TYPO", label: "اشتباه تایپی" },
  { value: "NAME_CHANGE", label: "تغییر نام فرد" },
  { value: "OTHER", label: "سایر" },
];

/** A reason is chosen, and «سایر» also carries a note (the server refuses it otherwise). */
export const reasonReady = (reason: string, note: string): boolean => reason !== "" && (reason !== "OTHER" || note.trim() !== "");
