/** Part lines (redesign-parts-form): wording, quantity parsing and the similar-name match of «سایر». */
import type { PartLine } from "../api/types";
import { toPersianDigits } from "./dates";

/** A failure report declares consumption; a material request and a topic ask (Supervisor, 2026-12-27). */
export const partLinesLabel = (kind: string | null | undefined) =>
  kind === "FAILURE" ? "قطعات مصرفی" : kind === "MATERIAL_REQUEST" || kind === "TOPIC" ? "اقلام درخواستی" : "قطعات و مواد";

export const lineText = (l: PartLine) => `${l.name}: ${toPersianDigits(String(l.quantity))} ${l.unit_name}`;

const toLatinDigits = (s: string) => s.replace(/[۰-۹]/g, (d) => String("۰۱۲۳۴۵۶۷۸۹".indexOf(d))).replace(/[٠-٩]/g, (d) => String("٠١٢٣٤٥٦٧٨٩".indexOf(d)));

/** null unless a number above 0, at most 1,000,000, with up to 2 decimals. */
export function parseQuantity(text: string): string | null {
  const s = toLatinDigits(text.trim()).replace(/[٫/]/g, ".");
  if (!/^\d+(\.\d{1,2})?$/.test(s)) return null;
  const n = Number(s);
  return n > 0 && n <= 1_000_000 ? s : null;
}

export const foldName = (s: string) => toLatinDigits(s).replace(/[يى]/g, "ی").replace(/ك/g, "ک").replace(/[\s\u200c]/g, "").toLowerCase();
