import type { EpisodeChip, EpisodeSummary } from "../api/types";
import { parseServerDate } from "./dates";
import { formatMinutes } from "./labor";

export const ROLE_LABEL: Record<string, string> = { OPEN: "شروع توقف", SESSION: "فعالیت", RESTORE: "رفع خرابی", INSTANT: "رفع در محل", REQUEST: "درخواست متریال" };

/** A chip is a list item (its CURRENT name) or a short free text. */
export const chipLabel = (c: EpisodeChip): string => c.name ?? c.text ?? "—";

/** Display only (statistics keep exact minutes): half-hour steps, rounded down. */
export function halfHourText(minutes: number): string {
  return minutes < 30 ? "کمتر از نیم ساعت" : formatMinutes(minutes - (minutes % 30));
}

/** Calendar time from the RECORDED stop start to the restore, or to now; not necessarily since the true failure. */
export function failureText(e: { started_at: string; ended_at?: string | null }, now: Date = new Date()): string {
  const end = e.ended_at ? parseServerDate(e.ended_at) : now;
  const text = halfHourText(Math.floor((end.getTime() - parseServerDate(e.started_at).getTime()) / 60_000));
  return e.ended_at ? text : `تا اکنون ${text}`;
}

/** Downtime in operating hours. «تا اکنون X» for an open episode, the plain duration for a closed one. */
export function downtimeText(e: Pick<EpisodeSummary, "is_open" | "downtime_minutes" | "downtime_so_far_minutes">): string {
  if (e.is_open) return `تا اکنون ${halfHourText(e.downtime_so_far_minutes ?? 0)}`;
  return halfHourText(e.downtime_minutes);
}

/** Both figures on one line. */
export const durationsText = (e: Parameters<typeof downtimeText>[0] & Parameters<typeof failureText>[0]) =>
  `مدت خرابی: ${failureText(e)} · توقف در ساعت کاری: ${downtimeText(e)}`;
