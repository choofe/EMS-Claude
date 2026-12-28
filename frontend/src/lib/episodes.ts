import type { EpisodeChip, EpisodeSummary } from "../api/types";
import { parseServerDate, toPersianDigits } from "./dates";

export const ROLE_LABEL: Record<string, string> = { OPEN: "شروع توقف", SESSION: "فعالیت", RESTORE: "رفع خرابی", INSTANT: "رفع در محل", REQUEST: "درخواست متریال" };

/** A chip is a list item (its CURRENT name) or a short free text. */
export const chipLabel = (c: EpisodeChip): string => c.name ?? c.text ?? "—";

const CALENDAR_DAY = 1440;

/** Display only (statistics keep exact minutes): whole hours rounded down, then days of `dayMinutes`. */
export function durationText(minutes: number, dayMinutes: number): string {
  if (minutes < 60) return "کمتر از یک ساعت";
  const days = Math.floor(minutes / dayMinutes);
  const hours = Math.floor((minutes - days * dayMinutes) / 60);
  return toPersianDigits([days ? `${days} روز` : "", hours ? `${hours} ساعت` : ""].filter(Boolean).join(" و "));
}

/** Calendar time from the RECORDED stop start to the restore, or to now; a day is 24 hours. */
export function failureText(e: { started_at: string; ended_at?: string | null }, now: Date = new Date()): string {
  const end = e.ended_at ? parseServerDate(e.ended_at) : now;
  const text = durationText(Math.floor((end.getTime() - parseServerDate(e.started_at).getTime()) / 60_000), CALENDAR_DAY);
  return e.ended_at ? text : `تا اکنون ${text}`;
}

/** Downtime in operating hours; a day is one operating day. «تا اکنون X» for an open episode. */
export function downtimeText(e: Pick<EpisodeSummary, "is_open" | "downtime_minutes" | "downtime_so_far_minutes" | "operating_day_minutes">): string {
  if (e.is_open) return `تا اکنون ${durationText(e.downtime_so_far_minutes ?? 0, e.operating_day_minutes)}`;
  return durationText(e.downtime_minutes, e.operating_day_minutes);
}

/** Both figures on one line. */
export const durationsText = (e: Parameters<typeof downtimeText>[0] & Parameters<typeof failureText>[0]) =>
  `مدت خرابی: ${failureText(e)} · توقف در ساعت کاری: ${downtimeText(e)}`;
