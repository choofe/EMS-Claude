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

export interface SummedLine { key: string; name: string; unit_name: string; quantity: number; requests: number; done: number }

/**
 * Listed parts of several requests added up by part AND unit, with the number of requests each came from. Free «سایر»
 * lines are never added up (equal words need not mean one item): they are returned apart, as written.
 */
export function sumRequestLines<R extends { followup_done: boolean; part_lines: PartLine[] }>(requests: R[]) {
  const sums = new Map<string, { line: PartLine; hundredths: number; from: Set<R> }>();
  const other: { line: PartLine; request: R }[] = [];
  for (const request of requests) {
    for (const line of request.part_lines) {
      if (line.part_id === null) { other.push({ line, request }); continue; }
      const key = `${line.part_id}:${line.unit_id}`;
      const sum = sums.get(key) ?? { line, hundredths: 0, from: new Set<R>() };
      sum.hundredths += Math.round(line.quantity * 100); // quantities have at most 2 decimals
      sum.from.add(request);
      sums.set(key, sum);
    }
  }
  const listed: SummedLine[] = [...sums].map(([key, s]) => ({
    key, name: s.line.name, unit_name: s.line.unit_name, quantity: s.hundredths / 100,
    requests: s.from.size, done: [...s.from].filter((r) => r.followup_done).length,
  }));
  return { listed, other };
}

export const summedText = (l: SummedLine) => `${l.name}: ${toPersianDigits(String(l.quantity))} ${l.unit_name}`;
export const inRequestsText = (n: number) => `در ${toPersianDigits(String(n))} درخواست`;
