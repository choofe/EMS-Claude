import type { ReportDetail } from "../../api/types";
import { formatEventTime, formatJalaliDateTime, toPersianDigits } from "../../lib/dates";
import { formatMinutes } from "../../lib/labor";
import { inRequestsText, lineText, partLinesLabel, sumRequestLines, summedText } from "../../lib/parts";

/** Hours as a messenger reader writes them: «۱/۵ ساعت». */
const hoursText = (ms: number) => `${toPersianDigits(String(Math.round(ms / 36_000) / 100)).replace(".", "/")} ساعت`;

/** Day, start time and how long the work took. No duration without an end (a restricted viewer gets none). */
function whenText(r: ReportDetail): string {
  if (r.time_unknown) return formatEventTime(r.event_datetime, true);
  const [day, time] = formatJalaliDateTime(r.event_datetime).split(" ");
  const span = r.ended_at ? new Date(r.ended_at).getTime() - new Date(r.event_datetime).getTime() : 0;
  return `${day}، شروع ${time}${span > 0 ? `، مدت ${hoursText(span)}` : ""}`;
}

/**
 * Lines of the requests still waiting. With more than one request they are grouped under each requester's name, once;
 * one person's listed parts are added up («در ۳ درخواست»), «سایر» lines stay as written.
 */
function requestedLines(r: ReportDetail): string[] {
  const own = r.report_type.kind === "MATERIAL_REQUEST" ? r.part_lines ?? [] : [];
  if (own.length) return own.map((l) => `- ${lineText(l)}`);
  const open = (r.requests ?? []).filter((q) => !q.followup_done && q.part_lines.length);
  return [...new Set(open.map((q) => q.creator.id))].flatMap((id) => {
    const theirs = open.filter((q) => q.creator.id === id);
    const { listed, other } = sumRequestLines(theirs);
    return [
      ...(open.length > 1 ? [`${theirs[0].creator.full_name}:`] : []),
      ...listed.map((l) => `- ${summedText(l)}${l.requests > 1 ? ` (${inRequestsText(l.requests)})` : ""}`),
      ...other.map((o) => `- ${lineText(o.line)}`),
    ];
  });
}

/**
 * The report as fixed-format plain text for a messenger (Supervisor, 2026-12-29): no report number, type or line notes.
 * Built ONLY from the server's answer for this viewer. People and their time are added only when asked for.
 */
export function reportText(r: ReportDetail, withPeople: boolean): string {
  const lines = [
    `تاریخ ساعت: ${whenText(r)}`,
    `کد تجهیز: ${r.equipment ? r.equipment.code : `عمومی، گروه ${r.group.name}`}`,
    `شرح فعالیت: ${r.description}`,
  ];
  if (withPeople && r.participants.length) {
    lines.push(r.participants_complete ? "ساعت و نفرات:" : "ساعت کار من:", ...r.participants.map((p) => `- ${p.full_name}: ${formatMinutes(p.minutes)}`));
  }
  if (r.report_type.kind !== "MATERIAL_REQUEST" && r.part_lines?.length) {
    lines.push(`${partLinesLabel(r.report_type.kind)}:`, ...r.part_lines.map((l) => `- ${lineText(l)}`));
  }
  if (r.failure) lines.push(`وضعیت تجهیز بعد از کار: ${r.failure.role === "RESTORE" || r.failure.role === "INSTANT" ? "رفع شد" : "متوقف"}`);
  const requested = requestedLines(r);
  if (requested.length) lines.push("قطعات درخواستی:", ...requested);
  return lines.join("\n");
}
