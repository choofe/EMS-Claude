/**
 * Pure logic of the report entry form (no React, fully unit-tested): state shape, which sections a report type
 * shows, client-side validation, and the conversions to/from the API bodies. The client check is a convenience
 * (fast messages); the server re-validates every rule (docs/report-creation.md) and is the authority.
 *
 * Labor and equipment follow ONE rule set per report type (2026-10-22):
 *   REQUIRED - always shown and mandatory; OPTIONAL - hidden until the author asks for it (button), then shown;
 *   NONE - not available at all. Data the author already entered stays in memory when the type changes, but the NEW type
 *   decides what is shown and what is sent — hidden data is never sent (and the author is told it is hidden).
 */
import type { DraftPartLine, DraftPayload, EntryConfig, FailureOutcome, Mode, ReportCreateBody, ReportType, TagIn } from "../../api/types";
import { dateTimeFromTexts, textsFromDate } from "../../lib/jalali";
import { MAX_MINUTES, splitMinutes, toMinutes } from "../../lib/labor";
import { parseQuantity, partLinesLabel } from "../../lib/parts";

export interface EquipmentOption { id: number; equipment_code: string; group_id: number; group_code: string; description: string | null }
export interface LaborRow { key: string; userId: number | null; name: string; hours: string; minutes: string }

export interface PartRow { key: string; isOther: boolean; partId: number | null; other: string; unitId: number | null; quantity: string; note: string }

export interface Chip { itemId: number | null; text: string }
export const MAX_CHIPS = 3;
export const MAX_CHIP_TEXT = 50;

/** When the stop began, relative to the work of a report that opens it (redesign-stop-time). Nothing is preselected. */
export interface StopStart { timing: "" | "SAME" | "EARLIER"; entry: "BEFORE" | "AT"; hours: string; minutes: string; dateText: string; timeText: string }
export const EMPTY_STOP: StopStart = { timing: "", entry: "BEFORE", hours: "", minutes: "", dateText: "", timeText: "" };

/** The report a material request is made from: the server takes equipment, group and stop from it. Unknown (null) after a failed lookup. */
export interface SourceRef { id: number; number: string | null; equipmentCode: string | null; groupName: string | null; groupId?: number }

/** A material request composed inside its base report and filed with it (`attached_request`). */
export interface PendingRequest { description: string; parts: PartRow[] }

export interface FormState {
  request?: PendingRequest | null;
  source?: SourceRef | null;
  stop?: StopStart; // absent in a local copy from before this field
  parts?: PartRow[]; // likewise
  equipment: EquipmentOption | null;
  groupId: number | "";
  typeId: number | "";
  dateText: string;
  timeText: string;
  description: string;
  labor: LaborRow[];
  laborOpened: boolean; // OPTIONAL labor: the author pressed «اضافه کردن ساعات افراد - اختیاری»
  equipmentOpened: boolean; // OPTIONAL equipment: the author pressed «افزودن تجهیز - اختیاری»
  authorRemoved: boolean; // the author's own row was deleted from the labor list (drives the warning)
  endDateText: string; // end of THIS report's work session; both end boxes empty = not given
  endTimeText: string;
  timeUnknown: boolean; // MONITORING only: just the date is known
  outcome: FailureOutcome | ""; // FAILURE only
  expectedEpisodeId: number | null; // the open episode the author saw when choosing the outcome
  noticeOnly: boolean; // FAILURE, opening a stop: only announce it (no end, no labor)
  causes: Chip[]; // the first one is the main cause
  // RESTORE only: the causes the stop had when the author first changed them; null = untouched, nothing is sent
  expectedCauses?: Chip[] | null; // absent in a local copy from before this field
  actions: Chip[];
  needsFollowup: boolean; // the author's choice, sent only for a type with followup_mode OPTIONAL
}

export type IssueField = "request" | "type" | "equipment" | "group" | "datetime" | "stop" | "end" | "outcome" | "causes" | "actions" | "description" | "labor" | "parts";
export interface Issue { field: IssueField; message: string }

let rowSeq = 0;
export const newRowKey = () => `row-${++rowSeq}`;

export function emptyState(now: Date = new Date()): FormState {
  return {
    equipment: null, groupId: "", typeId: "", ...textsFromDate(now), description: "", labor: [],
    laborOpened: false, equipmentOpened: false, authorRemoved: false,
    stop: EMPTY_STOP, endDateText: "", endTimeText: "", timeUnknown: false, outcome: "", expectedEpisodeId: null, noticeOnly: false, causes: [], expectedCauses: null, actions: [], needsFollowup: false,
  };
}

export const isFailure = (t: ReportType | undefined) => t?.kind === "FAILURE";
export const isMonitoring = (t: ReportType | undefined) => t?.kind === "MONITORING";
export const isRequest = (t: ReportType | undefined) => t?.kind === "MATERIAL_REQUEST";
/** Dated by the server: the form asks for no time. */
export const isServerDated = (t: ReportType | undefined) => isRequest(t) || t?.kind === "TOPIC";

/** Whether this report takes part lines: a material request needs one, monitoring and a stop notice take none. */
export function partsMode(t: ReportType | undefined, s: FormState): Mode {
  if (isRequest(t)) return "REQUIRED";
  return t?.kind === "FAILURE" && !isNotice(t, s) ? "OPTIONAL" : "NONE";
}
export const partRows = (s: FormState) => s.parts ?? [];
/** A row that names something: a chosen part or a typed «سایر» name. */
export const namedRow = (r: PartRow) => (r.isOther ? !!r.other.trim() : r.partId !== null);

/** The four situations of a failure report (docs/report-creation.md); null until an outcome is chosen. */
export type FailureRole = "OPEN" | "SESSION" | "RESTORE" | "INSTANT";
export function failureRole(t: ReportType | undefined, s: FormState): FailureRole | null {
  if (!isFailure(t) || !s.outcome) return null;
  const restored = s.outcome === "RESTORED";
  if (s.expectedEpisodeId !== null) return restored ? "RESTORE" : "SESSION";
  return restored ? "INSTANT" : "OPEN";
}
export const needsCause = (role: FailureRole | null) => role === "OPEN" || role === "INSTANT";
const chipKey = (c: Chip) => (c.itemId === null ? `t:${c.text.trim().replace(/\s+/g, " ")}` : `i:${c.itemId}`);
/** Same causes in the same order (the first is the main one). */
export const sameChips = (a: Chip[], b: Chip[]) => a.length === b.length && a.every((c, i) => chipKey(c) === chipKey(b[i]));
/** A restore form's cause choice against what the stop had: going back to it counts as untouched. */
export const causeEdit = (value: Chip[], seen: Chip[]) => (sameChips(value, seen) ? { causes: [], expectedCauses: null } : { causes: value, expectedCauses: seen });
/** A closing report that changed the causes of the stop. */
export const changesCauses = (role: FailureRole | null, s: FormState) => role === "RESTORE" && !!s.expectedCauses;
export const needsAction = (role: FailureRole | null) => role === "RESTORE" || role === "INSTANT";
/** The report that only announces a stop. The flag counts only while the report would open an episode. */
export const isNotice = (t: ReportType | undefined, s: FormState) => s.noticeOnly && failureRole(t, s) === "OPEN";
/** Every failure report except that notice needs the end of the work and at least one person. */
const needsSession = (t: ReportType | undefined, s: FormState) => failureRole(t, s) !== null && !isNotice(t, s);

/** The question is asked when a report opens a stop AND records work; a notice's only time already is the stop start. */
export const asksStop = (t: ReportType | undefined, s: FormState) => needsCause(failureRole(t, s)) && !isNotice(t, s);
export const stopOf = (s: FormState) => s.stop ?? EMPTY_STOP;

/** The stop start when it is EARLIER than the work: null while not (completely) entered. "Before" counts from the WORK start. */
export function earlierStopStart(s: FormState): Date | null {
  const stop = stopOf(s);
  if (stop.timing !== "EARLIER") return null;
  if (stop.entry === "AT") return dateTimeFromTexts(stop.dateText.trim() ? stop.dateText : s.dateText, stop.timeText);
  const work = dateTimeFromTexts(s.dateText, s.timeText);
  const before = toMinutes(stop.hours, stop.minutes);
  return work && before ? new Date(work.getTime() - before * 60_000) : null;
}

/** Whether a request can be filed WITH this report: a topic, or work on a stop that stays open (the server's rule). */
export function canAttach(t: ReportType | undefined, s: FormState): boolean {
  if (t?.kind === "TOPIC") return true;
  const role = failureRole(t, s);
  return (role === "OPEN" && !isNotice(t, s)) || role === "SESSION";
}
/** Something the author would miss if it were thrown away. */
export const requestHasContent = (r: PendingRequest | null | undefined) => !!r && (!!r.description.trim() || r.parts.some(namedRow));

const incompleteRow = (r: PartRow) => !namedRow(r) || r.unitId === null || parseQuantity(r.quantity) === null;
const toLines = (rows: PartRow[]) => rows.map((r) => ({
  part_id: r.isOther ? null : r.partId, other_name: r.isOther ? r.other.trim() : null, unit_id: r.unitId!,
  quantity: parseQuantity(r.quantity)!, note: r.note.trim() || null,
}));
const toDraftLines = (rows: PartRow[]) => rows.map((r) => ({
  part_id: r.isOther ? null : r.partId, other_name: r.isOther ? r.other : null, unit_id: r.unitId,
  quantity: r.quantity.slice(0, 16), note: r.note || null,
}));
const fromDraftLines = (lines: DraftPartLine[]): PartRow[] => lines.map((x) => ({
  key: newRowKey(), isOther: x.other_name !== null && x.other_name !== undefined, partId: x.part_id ?? null, other: x.other_name ?? "",
  unitId: x.unit_id ?? null, quantity: x.quantity ?? "", note: x.note ?? "",
}));

/** Nothing chosen or typed at all: stricter than `isBlank`, so a prefill that arrives late replaces nothing. */
export const isUntouched = (s: FormState) => isBlank(s) && s.typeId === "" && !s.equipment && !s.parts?.length && !s.request;

export function laborMode(t: ReportType | undefined, s?: FormState): Mode {
  if (s && isNotice(t, s)) return "NONE";
  if (s && needsSession(t, s)) return "REQUIRED";
  return t?.labor_mode ?? "REQUIRED";
}
export const sessionVisible = (t: ReportType | undefined, s: FormState) => !!t && t.labor_mode !== "NONE" && !isNotice(t, s) && !isServerDated(t);
export const timeUnknown = (t: ReportType | undefined, s: FormState) => isMonitoring(t) && s.timeUnknown;
export const equipmentMode = (t: ReportType | undefined): Mode => t?.equipment_mode ?? "REQUIRED";

/** Is the labor section on screen? */
export function laborVisible(t: ReportType | undefined, s: FormState): boolean {
  if (!t) return false;
  const mode = laborMode(t, s);
  return mode === "REQUIRED" || (mode === "OPTIONAL" && s.laborOpened);
}

export function equipmentVisible(t: ReportType | undefined, s: FormState): boolean {
  if (!t) return false;
  const mode = equipmentMode(t);
  return mode === "REQUIRED" || (mode === "OPTIONAL" && s.equipmentOpened);
}

/** The equipment that will actually be sent: the selected one, but only while the type shows the equipment field. */
export const effectiveEquipment = (t: ReportType | undefined, s: FormState) => (equipmentVisible(t, s) ? s.equipment : null);

/** A general report (no equipment sent) needs an explicit group. */
export const needsGroup = (t: ReportType | undefined, s: FormState) => !!t && equipmentMode(t) !== "REQUIRED" && !effectiveEquipment(t, s);

/** Context for "who may be listed": the equipment's group, or the explicit group of a general report. */
export function participantContext(t: ReportType | undefined, s: FormState): { equipment_id?: number; group_id?: number } | null {
  const eq = effectiveEquipment(t, s);
  if (eq) return { equipment_id: eq.id };
  return needsGroup(t, s) && s.groupId !== "" ? { group_id: s.groupId } : null;
}

export const rowMinutes = (r: LaborRow) => toMinutes(r.hours, r.minutes);

/** The start instant. A date-only report is sent as 08:00 of its date (the server stores exactly that). */
const startOf = (t: ReportType | undefined, s: FormState) => dateTimeFromTexts(s.dateText, timeUnknown(t, s) ? "08:00" : s.timeText);

/** The end instant: null = not given, "invalid" = half typed. An empty end date means the start date. */
export function endOf(s: FormState): Date | null | "invalid" {
  if (!s.endDateText.trim() && !s.endTimeText.trim()) return null;
  return dateTimeFromTexts(s.endDateText.trim() ? s.endDateText : s.dateText, s.endTimeText) ?? "invalid";
}

const sentEnd = (t: ReportType | undefined, s: FormState): Date | null => {
  if (!sessionVisible(t, s) || timeUnknown(t, s)) return null;
  const end = endOf(s);
  return end === "invalid" ? null : end;
};

export const toTag = (c: Chip): TagIn => (c.itemId !== null ? { item_id: c.itemId } : { other_text: c.text });
const fromTag = (x: TagIn): Chip => (x.item_id != null ? { itemId: x.item_id, text: "" } : { itemId: null, text: x.other_text ?? "" });

export function authorRow(author: { id: number; full_name: string }, minutes: number): LaborRow {
  return { key: newRowKey(), userId: author.id, name: author.full_name, ...splitMinutes(minutes) };
}

/**
 * Called when the type changes or the labor section opens: a visible, empty labor section starts with the author and
 * the default minutes pre-filled, unless the author removed themselves on purpose. This is only a pre-fill the author
 * sees and can edit — the server never invents labor.
 */
export function withDefaultLabor(s: FormState, t: ReportType | undefined, author: { id: number; full_name: string }, defaultMinutes: number): FormState {
  if (!laborVisible(t, s) || s.labor.length > 0 || s.authorRemoved) return s;
  return { ...s, labor: [authorRow(author, defaultMinutes)] };
}

/** What the NEW type hides of what the author already entered and could see (shown to them, never silently dropped or sent). */
export function hiddenByTypeChange(prev: ReportType | undefined, next: ReportType | undefined, s: FormState): string[] {
  const out: string[] = [];
  if (s.labor.some((r) => r.userId !== null) && laborVisible(prev, s) && !laborVisible(next, s)) {
    out.push(laborMode(next) === "NONE"
      ? "این نوع گزارش ساعت کار ندارد؛ ساعت‌های واردشده ارسال نمی‌شود."
      : "ساعت‌های واردشده در این نوع نمایش داده نمی‌شود و ارسال نخواهد شد؛ با «اضافه کردن ساعات افراد» یا بازگشت به نوع قبلی برمی‌گردد.");
  }
  if (s.equipment && equipmentVisible(prev, s) && !equipmentVisible(next, s)) {
    out.push(equipmentMode(next) === "NONE"
      ? "این نوع گزارش تجهیز ندارد؛ تجهیز انتخاب‌شده ارسال نمی‌شود."
      : "تجهیز انتخاب‌شده در این نوع نمایش داده نمی‌شود و ارسال نخواهد شد؛ با «افزودن تجهیز» یا بازگشت به نوع قبلی برمی‌گردد.");
  }
  if (partRows(s).some(namedRow) && partsMode(prev, s) !== "NONE") {
    if (partsMode(next, s) === "NONE") out.push("این نوع گزارش ردیف قطعه ندارد؛ ردیف‌های واردشده ارسال نمی‌شود.");
    else if (partLinesLabel(prev?.kind) !== partLinesLabel(next?.kind)) out.push(`ردیف‌های قطعه در این نوع به‌عنوان «${partLinesLabel(next?.kind)}» ثبت می‌شود؛ آن‌ها را بررسی کنید.`);
  }
  return out;
}

export function validate(s: FormState, t: ReportType | undefined, cfg: EntryConfig, now: Date = new Date(), episodeStartedAt: string | null = null): Issue[] {
  const issues: Issue[] = [];
  if (!t) issues.push({ field: "type", message: "نوع گزارش را انتخاب کنید." });

  if (t) {
    if (equipmentMode(t) === "REQUIRED" && !s.equipment) issues.push({ field: "equipment", message: "تجهیز را انتخاب کنید." });
    if (needsGroup(t, s) && !s.source && s.groupId === "") issues.push({ field: "group", message: "گروه را انتخاب کنید." });
  }

  // a material request is dated by the server: its date boxes are not on screen
  const when = isServerDated(t) ? now : startOf(t, s);
  const latest = now.getTime() + cfg.future_tolerance_minutes * 60_000;
  if (timeUnknown(t, s)) {
    if (!when) issues.push({ field: "datetime", message: "تاریخ را درست وارد کنید (مثلاً ۱۴۰۵/۰۷/۲۵)." });
    else if (when.getTime() > dateTimeFromTexts(textsFromDate(now).dateText, "08:00")!.getTime()) issues.push({ field: "datetime", message: "تاریخ رویداد نمی‌تواند در آینده باشد." });
  } else if (!when) issues.push({ field: "datetime", message: "تاریخ (مثلاً ۱۴۰۵/۰۷/۲۵) و ساعت (مثلاً ۱۴:۳۰) را درست وارد کنید." });
  else if (when.getTime() > latest) issues.push({ field: "datetime", message: "زمان رویداد نمی‌تواند در آینده باشد." });

  if (asksStop(t, s)) {
    const earlier = earlierStopStart(s);
    if (!stopOf(s).timing) issues.push({ field: "stop", message: "مشخص کنید توقف از چه زمانی شروع شده است." });
    else if (stopOf(s).timing === "EARLIER") {
      if (!earlier) issues.push({ field: "stop", message: "زمان شروع توقف را کامل و درست وارد کنید." });
      else if (when && earlier.getTime() >= when.getTime()) issues.push({ field: "stop", message: "شروع توقف باید پیش از شروع این کار باشد." });
    }
  }

  const role = failureRole(t, s);
  let sessionMinutes: number | null = null;
  if (sessionVisible(t, s) && !timeUnknown(t, s)) {
    const end = endOf(s);
    if (end === "invalid") issues.push({ field: "end", message: "تاریخ و ساعت پایان کار را درست وارد کنید." });
    else if (end === null) { if (needsSession(t, s)) issues.push({ field: "end", message: "پایان این کار را وارد کنید." }); }
    else if (when && end.getTime() <= when.getTime()) issues.push({ field: "end", message: "پایان کار باید بعد از شروع آن باشد." });
    else if (end.getTime() > latest) issues.push({ field: "end", message: "پایان کار نمی‌تواند در آینده باشد." });
    else if (when) sessionMinutes = Math.floor((end.getTime() - when.getTime()) / 60_000);
  }
  if (isFailure(t)) {
    if (!role) issues.push({ field: "outcome", message: "وضعیت تجهیز بعد از این کار را انتخاب کنید." });
    else if (s.expectedEpisodeId !== null && episodeStartedAt && when && when.getTime() < new Date(episodeStartedAt).getTime()) {
      issues.push({ field: "datetime", message: "شروع این کار نمی‌تواند پیش از شروع توقف باشد؛ اصلاح زمان توقف با مدیر است." });
    }
    if ((needsCause(role) || changesCauses(role, s)) && s.causes.length === 0) issues.push({ field: "causes", message: "عامل خرابی را انتخاب کنید." });
    if (needsAction(role) && s.actions.length === 0) issues.push({ field: "actions", message: "اقدام رفع خرابی را انتخاب کنید." });
  }

  const desc = s.description.trim();
  if (!desc) issues.push({ field: "description", message: "توضیحات را بنویسید." });
  else if (desc.length > cfg.max_description_length) issues.push({ field: "description", message: "توضیحات بیش از حد مجاز طولانی است." });

  if (t && laborVisible(t, s)) {
    const named = s.labor.filter((r) => r.userId !== null);
    const seen = new Set<number>();
    for (const r of s.labor) {
      if (r.userId === null) { issues.push({ field: "labor", message: "برای یکی از ردیف‌های ساعت، فرد انتخاب نشده است." }); break; }
    }
    for (const r of named) {
      const m = rowMinutes(r);
      if (m === null || m < 1) issues.push({ field: "labor", message: `ساعت کار «${r.name}» باید عددی صحیح و بیشتر از صفر باشد.` });
      else if (m > cfg.max_participant_minutes) issues.push({ field: "labor", message: `ساعت کار «${r.name}» بیش از ۲۴ ساعت است.` });
      if (seen.has(r.userId!)) issues.push({ field: "labor", message: `«${r.name}» بیش از یک بار در فهرست آمده است.` });
      seen.add(r.userId!);
      if (m !== null && sessionMinutes !== null && m > sessionMinutes) issues.push({ field: "labor", message: `ساعت کار «${r.name}» از مدت این کار (از شروع تا پایان) بیشتر است.` });
    }
    if (laborMode(t, s) === "REQUIRED" && named.length === 0) {
      issues.push({ field: "labor", message: "ساعت کاری وارد نشده است. تا ثبت ساعت و حداقل یک نفر، گزارش ثبت نمی‌شود." });
    }
    if (named.length > cfg.max_participants) issues.push({ field: "labor", message: "تعداد افراد از حد مجاز بیشتر است." });
  }
  if (partsMode(t, s) !== "NONE") {
    const rows = partRows(s);
    const bad = (message: string) => issues.push({ field: "parts", message });
    if (partsMode(t, s) === "REQUIRED" && rows.length === 0) bad("دست‌کم یک قلم درخواستی ثبت کنید.");
    else if (rows.some(incompleteRow)) {
      bad("هر ردیف قطعه نام، واحد و مقدار بزرگ‌تر از صفر (حداکثر دو رقم اعشار) می‌خواهد؛ ردیف اضافه را حذف کنید.");
    }
  }
  if (s.request && canAttach(t, s)) {
    const text = s.request.description.trim();
    const bad = (message: string) => issues.push({ field: "request", message });
    if (!text) bad("شرح درخواست قطعه را بنویسید.");
    else if (text.length > cfg.max_description_length) bad("شرح درخواست قطعه بیش از حد مجاز طولانی است.");
    if (s.request.parts.length === 0) bad("درخواست قطعه دست‌کم یک قلم می‌خواهد.");
    else if (s.request.parts.some(incompleteRow)) bad("هر ردیف درخواست نام، واحد و مقدار بزرگ‌تر از صفر (حداکثر دو رقم اعشار) می‌خواهد؛ ردیف اضافه را حذف کنید.");
  }
  return issues;
}

/**
 * Build the POST /reports body with a trimmed description and only visible equipment and labor.
 * Throws Error("invalid form") for an invalid date/time or an unselected type; call validate first for all other rules.
 * `draftId` links the submission to a draft when non-null; `clientRequestId` supplies the optional idempotency key.
 */
export function buildCreateBody(s: FormState, t: ReportType, draftId: number | null, clientRequestId?: string): ReportCreateBody {
  const when = isServerDated(t) ? new Date() : startOf(t, s);
  if (!when || s.typeId === "") throw new Error("invalid form");
  const body: ReportCreateBody = {
    report_type_id: s.typeId,
    event_datetime: when.toISOString(),
    description: s.description.trim(), // what the counter, validate() and the server (which strips) all measure
    participants: laborVisible(t, s)
      ? s.labor.filter((r) => r.userId !== null).map((r) => ({ user_id: r.userId!, minutes: rowMinutes(r)! }))
      : [],
  };
  const eq = effectiveEquipment(t, s);
  if (eq) body.equipment_id = eq.id;
  else if (s.groupId !== "") body.group_id = s.groupId;
  const end = sentEnd(t, s);
  if (end) body.ended_at = end.toISOString();
  if (timeUnknown(t, s)) body.time_unknown = true;
  const role = failureRole(t, s);
  if (role) {
    body.failure_outcome = s.outcome as FailureOutcome;
    body.expected_episode_id = s.expectedEpisodeId;
    if (isNotice(t, s)) body.stop_notice_only = true;
    const earlier = asksStop(t, s) ? earlierStopStart(s) : null;
    if (earlier) body.stop_started_at = earlier.toISOString();
    if (needsCause(role)) body.failure_causes = s.causes.map(toTag);
    if (changesCauses(role, s)) {
      body.failure_causes = s.causes.map(toTag);
      body.expected_failure_causes = s.expectedCauses!.map(toTag);
    }
    if (needsAction(role)) body.restore_actions = s.actions.map(toTag);
  }
  // a request made from a stop keeps naming that stop, also from a restored draft: `409` if it is no longer the open one
  if (isRequest(t) && eq && s.expectedEpisodeId !== null) body.expected_episode_id = s.expectedEpisodeId;
  if (partsMode(t, s) !== "NONE" && partRows(s).length > 0) {
    body.part_lines = toLines(partRows(s));
  }
  if (t.followup_mode === "OPTIONAL" && s.needsFollowup) body.needs_followup = true;
  // made from another report: equipment, group and stop are that report's, whatever the form holds
  if (isRequest(t) && s.source) {
    body.source_report_id = s.source.id;
    delete body.equipment_id; delete body.group_id; delete body.expected_episode_id;
  }
  if (s.request && canAttach(t, s)) body.attached_request = { description: s.request.description.trim(), part_lines: toLines(s.request.parts) };
  if (draftId !== null) body.draft_id = draftId;
  if (clientRequestId) body.client_request_id = clientRequestId;
  return body;
}

/**
 * `maxDescription` = the server's description limit (entry-config). The server accepts a RAW draft text of up to twice that
 * (it trims later), so padding beyond it would make the draft save fail and a submit would lose its draft protection:
 * only then is the text trimmed; at or below it the text is kept exactly as typed (trailing spaces included).
 * Omitting the limit preserves the text; empty descriptions become null. This does not truncate overlong text.
 * Incomplete fields are allowed: invalid dates become null and labor minutes are clamped to 0..MAX_MINUTES.
 */
export function toDraftPayload(s: FormState, maxDescription = Number.POSITIVE_INFINITY): DraftPayload {
  // the type is not known here: a date-only choice is stored as such and only honoured for MONITORING when sent
  const when = dateTimeFromTexts(s.dateText, s.timeUnknown ? "08:00" : s.timeText);
  const end = endOf(s);
  return {
    source_report_id: s.source?.id ?? null,
    equipment_id: s.equipment?.id ?? null,
    group_id: s.equipment ? null : s.groupId === "" ? null : s.groupId,
    report_type_id: s.typeId === "" ? null : s.typeId,
    event_datetime: when ? when.toISOString() : null,
    ended_at: end === null || end === "invalid" ? null : end.toISOString(),
    time_unknown: s.timeUnknown,
    failure_outcome: s.outcome || null,
    expected_episode_id: s.expectedEpisodeId,
    stop_notice_only: s.noticeOnly,
    stop_timing: stopOf(s).timing || null,
    stop_entry: stopOf(s).entry,
    stop_before_hours: stopOf(s).hours.slice(0, 8),
    stop_before_minutes: stopOf(s).minutes.slice(0, 8),
    stop_date_text: stopOf(s).dateText.slice(0, 16),
    stop_time_text: stopOf(s).timeText.slice(0, 8),
    failure_causes: s.causes.map(toTag),
    expected_failure_causes: s.expectedCauses?.map(toTag) ?? null,
    restore_actions: s.actions.map(toTag),
    needs_followup: !!s.needsFollowup, // a local copy from before this field has none
    part_lines: toDraftLines(partRows(s)),
    attached_request: s.request ? {
      description: (s.request.description.length > maxDescription * 2 ? s.request.description.trim() : s.request.description) || null,
      part_lines: toDraftLines(s.request.parts),
    } : null,
    description: (s.description.length > maxDescription * 2 ? s.description.trim() : s.description) || null,
    participants: s.labor.map((r) => ({ user_id: r.userId, name: r.name || null, minutes: Math.min(Math.max(rowMinutes(r) ?? 0, 0), MAX_MINUTES) })),
  };
}

/** People, or part lines, from which a draft is worth keeping even without text (Supervisor, 2026-12-27). */
const KEEP_FROM = 3;

/**
 * Not worth keeping: no description, fewer than three people and fewer than three part lines. Such a form gets no local copy and no new server
 * draft, and a stored one like it is dropped, whatever else was chosen in it.
 */
export function isBlank(s: FormState): boolean {
  return !s.description.trim() && !s.request?.description.trim() && (s.request?.parts.filter(namedRow).length ?? 0) < KEEP_FROM && s.labor.filter((r) => r.userId !== null).length < KEEP_FROM && partRows(s).filter(namedRow).length < KEEP_FROM;
}

/**
 * Draft -> form. Ids in a draft are untrusted: equipment is re-resolved by the caller (it may have been moved or
 * deactivated since). Names come from the server lookup when possible, else from the name remembered in the draft
 * (display only; submit sends ids), else a placeholder.
 */
export function fromDraftPayload(p: DraftPayload, resolve: { equipment: EquipmentOption | null; names: Record<number, string>; source?: SourceRef | null }, now: Date = new Date()): FormState {
  const base = emptyState(p.event_datetime ? new Date(p.event_datetime) : now);
  return {
    ...base,
    equipment: resolve.equipment,
    groupId: resolve.equipment ? "" : p.group_id ?? "",
    typeId: p.report_type_id ?? "",
    description: p.description ?? "",
    labor: (p.participants ?? []).map((x) => ({
      key: newRowKey(), userId: x.user_id, name: x.user_id !== null ? resolve.names[x.user_id] ?? x.name ?? `کاربر ${x.user_id}` : "",
      ...(x.minutes > 0 ? splitMinutes(x.minutes) : { hours: "", minutes: "" }),
    })),
    laborOpened: (p.participants ?? []).length > 0,
    equipmentOpened: resolve.equipment !== null,
    ...(p.ended_at ? { endDateText: textsFromDate(new Date(p.ended_at)).dateText, endTimeText: textsFromDate(new Date(p.ended_at)).timeText } : {}),
    ...(p.time_unknown ? { timeUnknown: true, timeText: "" } : {}), // the stored 08:00 is a placeholder, never a real time
    outcome: p.failure_outcome ?? "",
    expectedEpisodeId: p.expected_episode_id ?? null,
    noticeOnly: !!(p.failure_outcome && p.stop_notice_only),
    needsFollowup: !!p.needs_followup,
    parts: fromDraftLines(p.part_lines ?? []),
    ...(p.attached_request ? { request: { description: p.attached_request.description ?? "", parts: fromDraftLines(p.attached_request.part_lines ?? []) } } : {}),
    // a draft saved without its group (the server allows that) takes the source's: the form shows no group box then
    ...(resolve.source ? { source: resolve.source, groupId: p.group_id ?? resolve.source.groupId ?? "" } : {}),
    stop: {
      timing: p.stop_timing ?? "", entry: p.stop_entry ?? "BEFORE",
      hours: p.stop_before_hours ?? "", minutes: p.stop_before_minutes ?? "",
      dateText: p.stop_date_text ?? "", timeText: p.stop_time_text ?? "",
    },
    // without an outcome there is no way to tell which stop the chips were chosen for: they are dropped
    causes: p.failure_outcome ? (p.failure_causes ?? []).map(fromTag) : [],
    expectedCauses: p.failure_outcome && p.expected_failure_causes ? p.expected_failure_causes.map(fromTag) : null,
    actions: p.failure_outcome ? (p.restore_actions ?? []).map(fromTag) : [],
  };
}
