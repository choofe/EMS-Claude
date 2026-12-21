import type { EpisodeChip, EpisodeSummary } from "../api/types";
import { formatMinutes } from "./labor";

export const ROLE_LABEL: Record<string, string> = { OPEN: "شروع توقف", SESSION: "فعالیت", RESTORE: "رفع خرابی", INSTANT: "رفع در محل" };

/** A chip is a list item (its CURRENT name) or a short free text. */
export const chipLabel = (c: EpisodeChip): string => c.name ?? c.text ?? "—";

/** «تا اکنون X» for an open episode, the plain duration for a closed one. */
export function downtimeText(e: Pick<EpisodeSummary, "is_open" | "downtime_minutes" | "downtime_so_far_minutes">): string {
  if (e.is_open) return `تا اکنون ${formatMinutes(e.downtime_so_far_minutes ?? 0)}`;
  return formatMinutes(e.downtime_minutes);
}
