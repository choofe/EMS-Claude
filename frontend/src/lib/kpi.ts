/** Display helpers of the statistics dashboard. The server computes every figure; nothing is recalculated here. */
import { toJalaliParts, toPersianDigits } from "./dates";
import { jalaliToDate, parseJalaliDateText } from "./jalali";

export const DASH = "—";
export const faNumber = (n: number | null) => (n === null ? DASH : toPersianDigits(String(n)).replace(".", "٫"));

/** Operating time in hours, not days: an operating day is shorter than 24 h and «days» would mislead. */
export function hoursText(minutes: number | null): string {
  if (minutes === null) return DASH;
  if (minutes < 60) return `${faNumber(minutes)} دقیقه`;
  return `${faNumber(Math.round(minutes / 6) / 10)} ساعت`;
}

/**
 * Rounded DOWN to one decimal. The server rounds a ratio to four places, so a tiny downtime can arrive as 1: `capped`
 * says there was one, and 100% is then not shown.
 */
export const percentText = (ratio: number | null, capped = false) =>
  ratio === null ? DASH : `${faNumber(Math.min(Math.floor(ratio * 1000 + 1e-6), capped ? 999 : 1000) / 10)}٪`;

/** Jalali bucket key of the server («1405», «1405-09», «1405-09-01»). */
export const bucketLabel = (key: string) => toPersianDigits(key.replace(/-/g, "/"));

const tehranDay = new Intl.DateTimeFormat("en-CA-u-nu-latn", { timeZone: "Asia/Tehran", year: "numeric", month: "2-digit", day: "2-digit" });

/** Typed Jalali date → the Gregorian Tehran day the API takes; null = not a real date. */
export function apiDay(text: string): string | null {
  const parsed = parseJalaliDateText(text);
  const noon = parsed && jalaliToDate({ ...parsed, hour: 12, minute: 0 });
  return noon ? tehranDay.format(noon) : null;
}

/** Default of the own panel: the last 60 days, the longest window a technician may ask for. */
export function recentRange(now: Date = new Date()): { from: string; to: string } {
  const text = (at: Date) => {
    const p = toJalaliParts(at);
    return `${p.year}/${String(p.month).padStart(2, "0")}/${String(p.day).padStart(2, "0")}`;
  };
  return { from: text(new Date(now.getTime() - 59 * 86_400_000)), to: text(now) };
}

/** Default range: the first day of the Jalali month five months back, up to today. */
export function defaultRange(now: Date = new Date()): { from: string; to: string } {
  const p = toJalaliParts(now);
  const text = (y: number, m: number, d: number) => `${y}/${String(m).padStart(2, "0")}/${String(d).padStart(2, "0")}`;
  const [year, month] = p.month > 5 ? [p.year, p.month - 5] : [p.year - 1, p.month + 7];
  return { from: text(year, month, 1), to: text(p.year, p.month, p.day) };
}
