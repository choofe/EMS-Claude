import type { EpisodeChip, ReportDetail } from "../../api/types";
import { formatEventTime, formatJalaliDateTime } from "../../lib/dates";
import { formatMinutes } from "../../lib/labor";
import { lineText, partLinesLabel } from "../../lib/parts";

const chips = (list: EpisodeChip[]) => list.map((c) => c.name ?? c.text).filter(Boolean).join("، ");

/**
 * The report as fixed-format plain text for a messenger. Built ONLY from the server's answer for this viewer, so a
 * restricted viewer gets no end time and no colleague's row. People and their time are added only when asked for.
 */
export function reportText(r: ReportDetail, withPeople: boolean): string {
  const lines = [
    `گزارش ${r.report_number} (${r.report_type.name_fa})`,
    r.equipment ? `تجهیز: ${r.equipment.code}` : `تجهیز: عمومی، گروه ${r.group.name}`,
    `زمان: ${formatEventTime(r.event_datetime, r.time_unknown)}${r.ended_at && !r.time_unknown ? ` تا ${formatJalaliDateTime(r.ended_at)}` : ""}`,
  ];
  if (r.failure) {
    lines.push(`وضعیت: ${r.failure.role === "RESTORE" || r.failure.role === "INSTANT" ? "رفع شد" : "متوقف"}`);
    if (r.failure.causes.length) lines.push(`علت: ${chips(r.failure.causes)}`);
    if (r.failure.actions.length) lines.push(`اقدام: ${chips(r.failure.actions)}`);
  }
  lines.push(`شرح: ${r.description}`, `ثبت‌کننده: ${r.creator.full_name}`);
  if (withPeople && r.participants.length) {
    lines.push(r.participants_complete ? "افراد:" : "ساعت کار من:", ...r.participants.map((p) => `- ${p.full_name}: ${formatMinutes(p.minutes)}`));
  }
  // at the end, without the line notes: those are for a later request file
  if (r.part_lines?.length) lines.push(`${partLinesLabel(r.report_type.kind)}:`, ...r.part_lines.map((l) => `- ${lineText(l)}`));
  return lines.join("\n");
}
