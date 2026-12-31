import { StoppedMonitoringDialog } from "./StoppedMonitoringDialog";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link as RouterLink } from "react-router-dom";
import { Alert, Box, Button, Checkbox, Chip, FormControlLabel, MenuItem, Paper, Stack, TextField, Typography } from "@mui/material";
import SaveIcon from "@mui/icons-material/SaveOutlined";
import { ApiError } from "../../api/http";
import { equipmentApi, reportTypesApi, reportsApi } from "../../api/resources";
import type { Draft, EntryConfig, ReportCreated, ReportType } from "../../api/types";
import { useAuth } from "../../auth/AuthProvider";
import { ErrorAlert, Loading, Ltr, PageHeader, ConfirmDialog } from "../../components/common";
import { formatJalaliDateTime, parseServerDate, toPersianDigits } from "../../lib/dates";
import { clearAllFor, clearLocal, clearUndo, loadLocal, loadUndo, makeSnapshot, saveLocal, saveUndo, type LocalSnapshot } from "../../lib/localDraft";
import { dueForSave } from "../../lib/saveSchedule";
import { useLoad } from "../../lib/useLoad";
import { dateTimeFromTexts } from "../../lib/jalali";
import { errorMessage } from "../../i18n/messages";
import { DateTimeField } from "./DateTimeField";
import { FailureSection, useFailureState } from "./FailureSection";
import { LaborSection } from "./LaborSection";
import { PartLinesSection } from "./PartLinesSection";
import { AttachedRequestSection } from "./AttachedRequestSection";
import { partLinesLabel } from "../../lib/parts";
import { EquipmentPicker } from "./pickers";
import { FavoritesToast, useFavorites } from "./favorites";
import { TypePicker, typeSummary } from "./TypePicker";
import { StopContext } from "./StopContext";
import { StopStartField } from "./StopStartField";
import { sourceOf, useSourcePrefill, useStopPrefill } from "./useStopPrefill";
import {
  buildCreateBody, effectiveEquipment, emptyState, equipmentMode, equipmentVisible, fromDraftPayload, hiddenByTypeChange, isBlank,
  endOf, failureRole, isFailure, isNotice, isMonitoring, laborMode, laborVisible, needsGroup, sessionVisible, timeUnknown, participantContext, toDraftPayload, validate, withDefaultLabor,
  type EquipmentOption, type FormState, type Issue, asksStop, earlierStopStart, EMPTY_STOP, isRequest, isServerDated, partRows, partsMode, canAttach, isUntouched, namedRow, requestHasContent, causeEdit } from "./reportForm";

const SAVE_WAIT_MS = 8000; // how long a submit waits for an in-flight save before going ahead
const LOCAL_WRITE_MS = 300; // the device-local working copy is written (almost) on every change
const TICK_MS = 1000; // time-based save thresholds are checked once a second
export const HEARTBEAT_MS = 60_000;

const lastTypeKey = (userId: number) => `ems.lastReportType.${userId}`;
function readLastType(userId: number): number | null {
  try { const v = localStorage.getItem(lastTypeKey(userId)); return v ? Number(v) : null; } catch { return null; }
}
function writeLastType(userId: number, typeId: number) {
  try { localStorage.setItem(lastTypeKey(userId), String(typeId)); } catch { /* private mode: not essential */ }
}

/** One id per submission attempt chain (see the idempotency key in docs/report-creation.md). */
const newRequestId = () => (typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : `r-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`);

type Restore =
  | { kind: "none" }
  | { kind: "server"; state: FormState }
  | { kind: "local"; snap: LocalSnapshot; goneFromServer: boolean }
  | { kind: "choose"; local: LocalSnapshot; server: { state: FormState; draft: Draft } };

interface Boot { cfg: EntryConfig; types: ReportType[]; draft: Draft | null; restore: Restore; quick: Awaited<ReturnType<typeof reportsApi.quickPick>> | null }

/**
 * Everything the form needs. The user's ONE server draft is re-resolved (its ids are untrusted) and compared with the
 * device-local working copy: restore automatically only when that cannot lose anything, otherwise let the author choose.
 */
async function bootstrap(author: { id: number; full_name: string }): Promise<Boot> {
  const [cfg, types, drafts, quick] = await Promise.all([
    reportsApi.entryConfig(), reportTypesApi.list(false), reportsApi.drafts(), reportsApi.quickPick().catch(() => null),
  ]);
  let draft: Draft | null = drafts[0] ?? null;
  let local = loadLocal(author.id);
  if (local && isBlank(local.form)) { clearLocal(author.id); local = null; }
  // An empty server draft is dropped, not restored. Should the delete fail, it is simply restored as before.
  if (draft && isBlank(fromDraftPayload(draft.payload, { equipment: null, names: {} }))) {
    const gone = await reportsApi.deleteDraft(draft.id).then(() => true).catch(() => false);
    if (gone) {
      draft = null;
      if (local) local = { ...local, baseDraftId: null, baseVersion: null }; // this device's content is not «deleted elsewhere»
    }
  }
  if (!draft) return { cfg, types, draft, quick, restore: local ? { kind: "local", snap: local, goneFromServer: local.baseDraftId !== null } : { kind: "none" } };

  const p = draft.payload;
  const equipment: EquipmentOption | null = p.equipment_id
    ? await equipmentApi.get(p.equipment_id).then((e) => (e.is_active ? e : null)).catch(() => null) : null;
  const ctx = equipment ? { equipment_id: equipment.id } : p.group_id ? { group_id: p.group_id } : null;
  const names: Record<number, string> = { [author.id]: author.full_name };
  if (ctx && (p.participants ?? []).some((x) => x.user_id !== null)) {
    for (const c of await reportsApi.candidates({ ...ctx, limit: 100 }).catch(() => [])) names[c.id] = c.full_name;
  }
  const linked = p.source_report_id;
  const source = linked
    ? await reportsApi.detail(linked).then(sourceOf).catch(() => ({ id: linked, number: null, equipmentCode: null, groupName: null })) : null;
  const state = fromDraftPayload(p, { equipment, names, source });
  if (!local) return { cfg, types, draft, quick, restore: { kind: "server", state } };
  if (local.baseDraftId === draft.id && local.baseVersion === draft.version) return { cfg, types, draft, quick, restore: { kind: "local", snap: local, goneFromServer: false } };
  return { cfg, types, draft, quick, restore: { kind: "choose", local, server: { state, draft } } };
}

export function ReportCreatePage() {
  const [epoch, setEpoch] = useState(0);
  const { user } = useAuth();
  // Each load is stamped with the epoch it belongs to, so a form is only ever built from data of the CURRENT epoch.
  // (Rendering the previous load's data while the new one was in flight resurrected a discarded draft — or showed a blank form
  // after "load the saved version" — because the form copies its boot data into state once, when it mounts.)
  const { data, error, loading } = useLoad(() => { const e = epoch; return bootstrap({ id: user!.id, full_name: user!.full_name }).then((boot) => ({ boot, e })); }, [epoch]);
  return (
    <>
      <PageHeader title="ثبت گزارش" />
      <ErrorAlert error={error} />
      {loading ? <Loading /> : data && data.e === epoch ? <ReportForm key={epoch} boot={data.boot} onReload={() => setEpoch((n) => n + 1)} /> : null}
    </>
  );
}

type SaveState =
  | { kind: "idle" } | { kind: "saving" } | { kind: "saved"; at: Date } | { kind: "error"; error: unknown }
  | { kind: "conflict" }   // the draft was changed (or another one created) on another tab/device
  | { kind: "gone" };      // the draft was submitted or deleted on another tab/device (or this copy is based on one that was)

const timeOf = (iso: string) => formatJalaliDateTime(iso).split(" ")[1] ?? "";

function ReportForm({ boot, onReload }: { boot: Boot; onReload: () => void }) {
  const { user } = useAuth();
  const { cfg, types, restore } = boot;
  const author = { id: user!.id, full_name: user!.full_name };
  const uid = author.id;
  const initial: FormState = restore.kind === "server" ? restore.state : restore.kind === "local" ? restore.snap.form : emptyState();
  const [form, setForm] = useState<FormState>(initial);
  const [choice, setChoice] = useState(restore.kind === "choose" ? restore : null);
  const [issues, setIssues] = useState<Issue[]>([]);
  const [serverError, setServerError] = useState<unknown>(null);
  const [created, setCreated] = useState<ReportCreated | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [discarding, setDiscarding] = useState(false);
  const [save, setSave] = useState<SaveState>(restore.kind === "local" && restore.goneFromServer ? { kind: "gone" } : { kind: "idle" });
  const [submitGone, setSubmitGone] = useState(false);
  const [stoppedAsk, setStoppedAsk] = useState<{ force: boolean; withoutRequest: boolean } | null>(null);
  const [online, setOnline] = useState(true);
  const [notice, setNotice] = useState<string | null>(null);
  const [typeNotices, setTypeNotices] = useState<string[]>([]);
  const [changingType, setChangingType] = useState(false);
  const [longAgo, setLongAgo] = useState<{ force: boolean; from: Date; withoutRequest: boolean } | null>(null);
  const [lastType, setLastType] = useState<number | null>(() => readLastType(uid));
  const [undo, setUndo] = useState<LocalSnapshot | null>(() => loadUndo(uid));
  const favorites = useFavorites(cfg.favorites_only);
  const [partsReload, setPartsReload] = useState(0);
  const [dropRequest, setDropRequest] = useState<{ force: boolean } | null>(null); // confirm filing without the pending request
  const [deletingRequest, setDeletingRequest] = useState(false);
  const [requestNotice, setRequestNotice] = useState<string | null>(null);
  const [stopReload, setStopReload] = useState(0); // a refused request must show the stop as it is now

  const type = types.find((t) => t.id === form.typeId);
  const formRef = useRef(form);
  formRef.current = form;
  const draftRef = useRef<{ id: number; version: number } | null>(boot.draft && restore.kind !== "none" && !(restore.kind === "local" && restore.goneFromServer) ? { id: boot.draft.id, version: boot.draft.version } : null);
  const chain = useRef<Promise<unknown>>(Promise.resolve());
  const staleDraft = useRef(false); // a save found the draft changed or gone elsewhere: autosave must stay off
  const halted = useRef(restore.kind === "choose" || (restore.kind === "local" && restore.goneFromServer)); // no autosave while a decision is pending
  const dirty = useRef(restore.kind === "local" && boot.draft?.version !== (restore.snap.baseVersion ?? -1)); // local copy newer than the server
  const dirtySince = useRef<number | null>(dirty.current ? Date.now() : null);
  const saves = useRef(boot.draft ? 3 : 0); // how many server saves were done: later ones need fewer changes (lib/saveSchedule.ts)
  const savedText = useRef(boot.draft?.payload.description ?? "");
  const skipChange = useRef(false); // set right before a programmatic load of the form: that is not an edit
  const lastForm = useRef(form);     // the effect only reacts to a form object that really changed (also under StrictMode double effects)
  const opRef = useRef<"submit" | "discard" | null>(null); // ONE in-flight operation at a time: submit and discard exclude each other
  const submitted = useRef(false); // after a successful submit nothing may be written locally or sent to the server any more
  const requestId = useRef(newRequestId());
  const localTimer = useRef<ReturnType<typeof setTimeout>>();

  /** Write the device-local working copy now (never touches the server). */
  const persistLocal = useCallback(() => {
    if (submitted.current) return;
    const s = formRef.current;
    if (isBlank(s)) { clearLocal(uid); return; }
    saveLocal(makeSnapshot(uid, s, { draftId: draftRef.current?.id ?? null, version: draftRef.current?.version ?? null }));
  }, [uid]);

  const saveNow = useCallback((): Promise<boolean> => {
    const run = async (): Promise<boolean> => {
      if (halted.current || submitted.current) return false;
      const s = formRef.current;
      if (isBlank(s) && !draftRef.current) { setSave({ kind: "idle" }); return true; } // nothing worth a server row
      setSave({ kind: "saving" });
      const payload = toDraftPayload(s, cfg.max_description_length);
      try {
        const d = draftRef.current
          ? await reportsApi.updateDraft(draftRef.current.id, payload, draftRef.current.version)
          : await reportsApi.createDraft(payload);
        draftRef.current = { id: d.id, version: d.version };
        saves.current += 1;
        savedText.current = s.description;
        dirty.current = JSON.stringify(toDraftPayload(formRef.current, cfg.max_description_length)) !== JSON.stringify(payload); // typed meanwhile?
        dirtySince.current = dirty.current ? Date.now() : null;
        persistLocal(); // the local copy now builds on this server version
        clearUndo(uid); setUndo(null); // the replaced version only has to survive until the next draft version
        setSave({ kind: "saved", at: new Date() });
        return true;
      } catch (e) {
        if (e instanceof ApiError && (e.code === "draft_version_conflict" || e.code === "draft_limit_reached")) {
          halted.current = true; staleDraft.current = true; setSave({ kind: "conflict" });
        } else if (e instanceof ApiError && e.code === "draft_not_found") {
          // Submitted/deleted elsewhere. NEVER recreate it from this (stale) tab: that resurrected drafts of reports already sent.
          halted.current = true; staleDraft.current = true; draftRef.current = null; setSave({ kind: "gone" });
        } else setSave({ kind: "error", error: e });
        return false;
      }
    };
    const p = chain.current.then(run, run);
    chain.current = p.catch(() => undefined);
    return p;
  }, [persistLocal, uid]);

  /** Server save only when the schedule says so (first: ~100 chars / ~25 s; later: fewer), and only once there is report text. */
  const evaluate = useCallback(() => {
    if (halted.current || !dirty.current) return;
    const s = formRef.current;
    if (draftRef.current === null && s.description.trim() === "") return;
    if (dirtySince.current === null) dirtySince.current = Date.now();
    if (dueForSave({ savesDone: saves.current, savedText: savedText.current, text: s.description, dirtySince: dirtySince.current, now: Date.now() })) void saveNow();
  }, [saveNow]);

  // every edit: mark dirty, write the local copy, check the schedule
  useEffect(() => {
    if (lastForm.current === form) return;
    lastForm.current = form;
    if (skipChange.current) { skipChange.current = false; return; }
    dirty.current = true;
    clearTimeout(localTimer.current);
    localTimer.current = setTimeout(persistLocal, LOCAL_WRITE_MS);
    evaluate();
    return () => clearTimeout(localTimer.current);
  }, [form, evaluate, persistLocal]);

  // time-based thresholds
  useEffect(() => {
    const id = setInterval(evaluate, TICK_MS);
    return () => clearInterval(id);
  }, [evaluate]);

  // phones suspend or kill a backgrounded page: keep the local copy current and save to the server at once when the page is hidden
  useEffect(() => {
    const onHide = () => {
      if (document.visibilityState !== "hidden") return;
      clearTimeout(localTimer.current);
      if (dirty.current) persistLocal();
      if (halted.current || !dirty.current) return;
      if (draftRef.current === null && formRef.current.description.trim() === "") return;
      void saveNow();
    };
    document.addEventListener("visibilitychange", onHide);
    return () => document.removeEventListener("visibilitychange", onHide);
  }, [saveNow, persistLocal]);

  // heartbeat: proves the session is alive while the form is open
  useEffect(() => {
    const id = setInterval(() => { reportsApi.heartbeat().then(() => setOnline(true)).catch(() => setOnline(false)); }, HEARTBEAT_MS);
    return () => clearInterval(id);
  }, []);

  const eq = effectiveEquipment(type, form);
  const groupNeeded = needsGroup(type, form);

  // a single group the user may use -> preselect it for general reports
  useEffect(() => {
    if (cfg.groups.length === 1 && form.groupId === "" && groupNeeded) setForm((f) => ({ ...f, groupId: cfg.groups[0].id }));
  }, [cfg.groups, form.groupId, groupNeeded]);

  const patch = (p: Partial<FormState>) => setForm((f) => ({ ...f, ...p }));

  const failure = useFailureState(isFailure(type) && eq ? eq.id : null);
  const openId = failure.state ? failure.state.open_episode?.id ?? null : undefined; // undefined: not known (yet)
  // The outcome means something only against the state it was chosen for (a restored draft, a 409): otherwise ask again.
  useEffect(() => {
    if (openId === undefined || !form.outcome || form.expectedEpisodeId === openId) return;
    // labor already on screen stays on screen: entered rows are never hidden silently
    // the chips were chosen for another stop: they must not be recorded on this one
    setForm((f) => ({ ...f, laborOpened: f.laborOpened || laborVisible(type, f) || (f.noticeOnly && f.labor.length > 0), outcome: "", expectedEpisodeId: null, noticeOnly: false, causes: [], expectedCauses: null, actions: [], stop: EMPTY_STOP }));
    setNotice(`وضعیت توقف این تجهیز تغییر کرده است؛ وضعیت را دوباره انتخاب کنید.${form.causes.length + form.actions.length ? " عامل و اقدام انتخاب‌شده پاک شد." : ""}`);
  }, [openId, form.outcome, form.expectedEpisodeId]);
  const role = failureRole(type, form);

  const failureType = types.find(isFailure);
  const monitoringType = types.find(isMonitoring);
  const prefill = useStopPrefill({
    ready: !choice, blank: isBlank(form),
    sameAsAsked: (id) => form.equipment?.id === id,
    fill: (equipment, request) => {
      const wanted = request ? types.find(isRequest) : failureType;
      if (!wanted) return;
      skipChange.current = true; // nothing typed yet: not worth a local copy or a draft
      setForm({ ...emptyState(), typeId: wanted.id, equipment, equipmentOpened: true, expectedEpisodeId: request });
    },
    holdsType: (request) => request === null || (formRef.current.expectedEpisodeId === request && isRequest(types.find((t) => t.id === formRef.current.typeId))),
    unavailable: () => setNotice("این تجهیز برای ثبت گزارش در دسترس شما نیست."),
  });
  const fromReport = useSourcePrefill({
    ready: !choice, blank: isUntouched(form),
    holds: (id) => formRef.current.source?.id === id,
    fill: (r) => {
      const wanted = types.find(isRequest);
      if (!wanted) return;
      skipChange.current = true;
      setForm(withDefaultLabor({ ...emptyState(), typeId: wanted.id, source: sourceOf(r), groupId: r.group.id }, wanted, author, cfg.default_labor_minutes));
    },
    unavailable: () => setNotice("از این گزارش الان نمی‌توان درخواست قطعه ساخت."),
  });
  const source = isRequest(type) ? form.source : null;
  // a restore shorter than the advisory threshold, reported as a stop that opened and closed at once
  const end = endOf(form);
  const start = dateTimeFromTexts(form.dateText, form.timeText);
  const stopStart = (asksStop(type, form) ? earlierStopStart(form) : null) ?? start;
  const shortStop = role === "INSTANT" && stopStart !== null && end instanceof Date && end > stopStart
    && end.getTime() - stopStart.getTime() < cfg.failure_advisory_minutes * 60_000;

  function chooseType(id: number) {
    const next = types.find((t) => t.id === id);
    const moved = { ...form, typeId: id, timeUnknown: false };
    setTypeNotices(hiddenByTypeChange(type, next, moved));
    setForm(withDefaultLabor(moved, next, author, cfg.default_labor_minutes));
    setChangingType(false);
    setLastType(id);
    writeLastType(uid, id);
  }
  const openLabor = () => setForm((f) => withDefaultLabor({ ...f, laborOpened: true }, type, author, cfg.default_labor_minutes));
  const context = participantContext(type, form);
  const descLen = form.description.trim().length; // same basis as validate() and the server (both trim)
  const issueOf = (field: Issue["field"]) => issues.find((i) => i.field === field)?.message;
  const laborIssues = issues.filter((i) => i.field === "labor").map((i) => i.message).join(" ");

  // Eligible participants depend on the report's group. When the group changes, people who are not eligible there are
  // removed with a visible notice; the server re-checks everything on submit anyway.
  const groupKey = eq ? eq.group_id : groupNeeded && form.groupId !== "" ? form.groupId : null;
  const lastGroup = useRef<number | null>(groupKey);
  useEffect(() => {
    if (groupKey === null) return;
    const previous = lastGroup.current;
    lastGroup.current = groupKey;
    if (previous === null || previous === groupKey) return;
    if (!formRef.current.labor.some((r) => r.userId !== null)) return;
    const ctx = eq ? { equipment_id: eq.id } : { group_id: groupKey };
    let alive = true;
    reportsApi.candidates({ ...ctx, limit: 100 }).then((list) => {
      if (!alive || list.length >= 100) return; // an incomplete list proves nothing: leave it to the server
      const ok = new Set(list.map((c) => c.id));
      const gone = formRef.current.labor.filter((r) => r.userId !== null && !ok.has(r.userId));
      if (gone.length === 0) return;
      setForm((f) => ({
        ...f, labor: f.labor.filter((r) => r.userId === null || ok.has(r.userId)),
        authorRemoved: f.authorRemoved || gone.some((r) => r.userId === author.id),
      }));
      setNotice(`گروه گزارش تغییر کرد؛ این افراد در گروه جدید مجاز نیستند و از فهرست ساعت‌ها حذف شدند: ${gone.map((r) => r.name).join("، ")}`);
    }).catch(() => undefined);
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [groupKey]);

  /** Two versions exist (this device vs the server): the author decides; the other one is kept for «واگرد». */
  function pick(which: "local" | "server") {
    if (!choice) return;
    const { local, server } = choice;
    const base = { draftId: server.draft.id, version: server.draft.version };
    const replaced = which === "local" ? makeSnapshot(uid, server.state, base, new Date(server.draft.updated_at)) : local;
    saveUndo(replaced); setUndo(replaced);
    draftRef.current = { id: server.draft.id, version: server.draft.version };
    savedText.current = server.draft.payload.description ?? "";
    saves.current = 3;
    halted.current = false;
    skipChange.current = true;
    dirty.current = which === "local"; // this device's copy still has to reach the server
    dirtySince.current = which === "local" ? Date.now() : null;
    setForm(which === "local" ? local.form : server.state);
    if (which === "server") saveLocal(makeSnapshot(uid, server.state, base)); else persistLocalSoon();
    setChoice(null);
  }
  const persistLocalSoon = () => { clearTimeout(localTimer.current); localTimer.current = setTimeout(persistLocal, 0); };

  function restoreReplaced() {
    if (!undo || opRef.current) return;
    const current = makeSnapshot(uid, formRef.current, { draftId: draftRef.current?.id ?? null, version: draftRef.current?.version ?? null });
    saveUndo(current); setUndo(current);
    skipChange.current = false; // an edit: it must reach the local copy and, in time, the server
    setForm(undo.form);
  }

  // The pending request follows its base report: say so when the base it will be filed with changes, or can carry it again.
  const attachable = canAttach(type, form) && !form.source;
  const baseKey = attachable ? `${eq?.id ?? ""}|${groupKey ?? ""}|${form.expectedEpisodeId ?? ""}` : null;
  const lastBase = useRef({ key: baseKey, lost: false });
  useEffect(() => {
    const last = lastBase.current;
    if (baseKey === null) { lastBase.current = { ...last, lost: true }; setRequestNotice(null); return; }
    lastBase.current = { key: baseKey, lost: false };
    if (!formRef.current.request || last.key === null) return;
    if (last.key !== baseKey) setRequestNotice("گزارش مبنا تغییر کرد؛ درخواست قطعهٔ همراه با تجهیز و گروه تازه ثبت می‌شود. اقلام آن را بررسی کنید.");
    else if (last.lost) setRequestNotice("درخواست قطعه دوباره همراه این گزارش است.");
  }, [baseKey]);
  const requestPlace = eq ? `تجهیز ${eq.equipment_code} · گروه ${eq.group_code}` : cfg.groups.find((g) => g.id === form.groupId)?.name ?? "";
  // lines kept from an older draft on a kind that takes none
  const hiddenLines = type && !isFailure(type) && !isRequest(type) ? partRows(form).filter(namedRow) : [];

  const removeRequest = () => { patch({ request: null }); setRequestNotice(null); };

  async function submit(force = false, confirmed = false, withoutRequest = false, stoppedOk = false) {
    if (opRef.current) return; // Enter pressed twice / double tap / a discard is running
    setServerError(null);
    const found = validate(form, type, cfg, new Date(), failure.state?.open_episode?.started_at ?? null);
    if (isFailure(type) && eq && !failure.state) found.push({ field: "outcome", message: "وضعیت توقف تجهیز هنوز از سرور دریافت نشده است." });
    setIssues(found);
    if (found.length || !type) return;
    if (!withoutRequest && requestHasContent(form.request) && !canAttach(type, form)) { setDropRequest({ force }); return; }
    // a mistyped date here moves the whole stop, and only management can correct it
    const from = asksStop(type, form) ? earlierStopStart(form) : null;
    const work = dateTimeFromTexts(form.dateText, form.timeText);
    if (!confirmed && from && work && work.getTime() - from.getTime() > 24 * 3_600_000) { setLongAgo({ force, from, withoutRequest }); return; }
    opRef.current = "submit";
    halted.current = true; // no autosave may race with the submit
    clearTimeout(localTimer.current);
    setSubmitting(true);
    if (force) { draftRef.current = null; requestId.current = newRequestId(); setSubmitGone(false); setSave({ kind: "idle" }); }
    // let an in-flight save finish so we submit from its draft — but never wait forever (offline: that froze the page)
    await Promise.race([chain.current, new Promise((r) => setTimeout(r, SAVE_WAIT_MS))]);
    if (!draftRef.current) {
      // Submit FROM a draft: the server consumes it in the same transaction, which also protects a second device or tab
      // that still holds the same draft from creating a duplicate.
      try {
        const d = await reportsApi.createDraft(toDraftPayload(form, cfg.max_description_length));
        draftRef.current = { id: d.id, version: d.version };
      } catch { /* e.g. another draft exists elsewhere, or offline: submit without this protection */ }
    }
    try {
      const body = buildCreateBody(form, type, draftRef.current?.id ?? null, requestId.current);
      const report = await reportsApi.create(stoppedOk ? { ...body, confirm_stopped: true } : body);
      draftRef.current = null; // consumed by the server in the same transaction
      submitted.current = true; dirty.current = false; dirtySince.current = null; clearTimeout(localTimer.current); // no stale write may resurrect it
      clearAllFor(uid); setUndo(null);
      writeLastType(uid, type.id);
      prefill.keep(); // the request (and a lookup still running for it) belongs to the report just filed
      setCreated(report);
      setRequestNotice(null);
    } catch (e) {
      if (e instanceof ApiError && e.code === "monitoring_confirm_stopped") {
        halted.current = false;
        setStoppedAsk({ force, withoutRequest });
        return;
      }
      setServerError(e);
      if (e instanceof ApiError && e.code === "draft_not_found") {
        // The draft is gone: this report may already have been submitted from another tab/device. Do NOT let a plain retry
        // create a second one — the author must say so explicitly.
        draftRef.current = null; halted.current = true; setSubmitGone(true);
      } else halted.current = false;
      if (e instanceof ApiError && ["part_unit_changed", "part_inactive", "part_not_found", "unit_inactive", "unit_not_found"].includes(e.code)) setPartsReload((n) => n + 1);
      if (e instanceof ApiError && e.code === "failure_causes_changed") {
        patch({ causes: [], expectedCauses: null }); // the picker shows the new causes again
        failure.reload();
      }
      if (e instanceof ApiError && e.code === "failure_state_changed") {
        failure.reload();
        if (isRequest(type) && form.expectedEpisodeId !== null) {
          patch({ expectedEpisodeId: null }); // the author is told: a second submit files an ordinary request
          prefill.keep();
          setStopReload((n) => n + 1);
          setNotice("آن توقف دیگر باز نیست. اگر توقف دیگری روی تجهیز باز باشد در فرم نشان داده می‌شود و درخواست به همان وصل می‌شود؛ بررسی کنید و دوباره «ثبت گزارش» را بزنید.");
        }
      }
    } finally {
      opRef.current = null;
      setSubmitting(false);
    }
  }

  async function discardDraft() {
    if (opRef.current) return; // a pending submit uses this very draft; a second discard would race with the first
    opRef.current = "discard"; setDiscarding(true);
    const wasHalted = halted.current;
    halted.current = true;
    await Promise.race([chain.current, new Promise((r) => setTimeout(r, SAVE_WAIT_MS))]);
    if (draftRef.current) {
      try {
        await reportsApi.deleteDraft(draftRef.current.id);
      } catch (e) {
        if (!(e instanceof ApiError && e.code === "draft_not_found")) { // already gone is as good as deleted
          halted.current = wasHalted || staleDraft.current; opRef.current = null; setDiscarding(false);
          setNotice(`دورانداختن پیش‌نویس انجام نشد: ${errorMessage(e)}`);
          return;
        }
      }
    }
    draftRef.current = null;
    clearAllFor(uid);
    onReload();
  }

  const blocked = save.kind === "gone" || submitGone;

  if (created) {
    return (
      <Paper variant="outlined" sx={{ p: 3 }}>
        <Alert severity="success" sx={{ mb: 2 }}>
          گزارش ثبت شد. شمارهٔ گزارش: <Box component="span" dir="ltr" sx={{ fontWeight: 700, unicodeBidi: "embed" }}>{created.report_number}</Box>
          {created.already_created && " (این گزارش قبلاً با همین درخواست ثبت شده بود؛ گزارش تکراری ساخته نشد.)"}
        </Alert>
        {created.attached_request && (
          <Alert severity="success" sx={{ mb: 2 }}>
            درخواست قطعهٔ همراه هم ثبت شد. شماره: <Box component="span" dir="ltr" sx={{ fontWeight: 700, unicodeBidi: "embed" }}>{created.attached_request.report_number}</Box>
          </Alert>
        )}
        <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>زمان ثبت در سامانه: {formatJalaliDateTime(created.created_at)}</Typography>
        <Button variant="contained" onClick={() => {
          submitted.current = false; draftRef.current = null; halted.current = false; skipChange.current = true; dirty.current = false; dirtySince.current = null; saves.current = 0; savedText.current = "";
          requestId.current = newRequestId(); setCreated(null); setForm(emptyState()); setIssues([]); setTypeNotices([]); setSave({ kind: "idle" }); setSubmitGone(false);
        }}>
          ثبت گزارش جدید
        </Button>
      </Paper>
    );
  }

  if (choice) {
    // Device and server clocks can differ a little: "newer" is only claimed when the gap is at least a minute.
    const gap = parseServerDate(choice.local.savedAt).getTime() - parseServerDate(choice.server.draft.updated_at).getTime();
    const newer = Math.abs(gap) < 60_000 ? null : gap > 0 ? "local" : "server";
    return (
      <Paper variant="outlined" sx={{ p: 2 }}>
        <Typography variant="subtitle1" sx={{ mb: 1 }}>از این گزارش دو نسخه دارید. کدام را ادامه می‌دهید؟</Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
          نسخه‌ی سرور ممکن است از همین دستگاه یا از دستگاه دیگری ذخیره شده باشد. نسخه‌ای که انتخاب نکنید نگه داشته می‌شود و با «بازگرداندن» به آن برمی‌گردید.
        </Typography>
        <Stack direction={{ xs: "column", sm: "row" }} gap={1.5}>
          <Button variant={newer === "local" ? "contained" : "outlined"} onClick={() => pick("local")}>
            نسخه‌ی این دستگاه ({formatJalaliDateTime(choice.local.savedAt)}){newer === "local" ? " — جدیدتر" : ""}
          </Button>
          <Button variant={newer === "server" ? "contained" : "outlined"} onClick={() => pick("server")}>
            نسخه‌ی سرور ({formatJalaliDateTime(choice.server.draft.updated_at)}){newer === "server" ? " — جدیدتر" : ""}
          </Button>
        </Stack>
      </Paper>
    );
  }

  const showChooser = form.typeId === "" || changingType;

  return (
    <>
    <Stack gap={2} component="form" noValidate onSubmit={(e) => { e.preventDefault(); void submit(); }}>
      {stoppedAsk && <StoppedMonitoringDialog onBack={() => setStoppedAsk(null)}
        onContinue={() => { setStoppedAsk(null); void submit(false, true, stoppedAsk.withoutRequest, true); }} />}
      {/* While the request is pending nothing can be edited: edits made after the submitted snapshot would be neither in the report
          nor recoverable (the success screen replaces the form and the local copy is cleared). A disabled fieldset disables every
          native control and button inside; pointer events are also blocked for the custom (non-native) controls. */}
      <Box component="fieldset" disabled={submitting || discarding} aria-busy={submitting || discarding}
        sx={{ border: 0, m: 0, p: 0, minWidth: 0, display: "flex", flexDirection: "column", gap: 2, pointerEvents: submitting || discarding ? "none" : undefined, opacity: submitting || discarding ? 0.7 : 1 }}>
      {restore.kind === "server" && <Alert severity="info" action={<Button color="inherit" size="small" onClick={() => void discardDraft()}>دورانداختن پیش‌نویس</Button>}>پیش‌نویس قبلی شما بازیابی شد.</Alert>}
      {restore.kind === "local" && !restore.goneFromServer && <Alert severity="info" action={<Button color="inherit" size="small" onClick={() => void discardDraft()}>دورانداختن پیش‌نویس</Button>}>نسخه‌ی ذخیره‌نشده‌ی این دستگاه (ساعت {timeOf(restore.snap.savedAt)}) بازیابی شد.</Alert>}
      {undo && <Alert severity="info" action={<Button color="inherit" size="small" onClick={restoreReplaced}>بازگرداندن</Button>}>نسخه‌ی دیگری از این گزارش (ساعت {timeOf(undo.savedAt)}) نگه داشته شده است.</Alert>}
      {!online && <Alert severity="warning">ارتباط با سرور قطع است. تا برقراری ارتباط، تغییرات فقط روی همین دستگاه نگه داشته می‌شوند؛ صفحه را نبندید.</Alert>}
      {save.kind === "conflict" && (
        <Alert severity="error" action={<Button color="inherit" size="small" onClick={onReload}>بارگذاری نسخهٔ ذخیره‌شده</Button>}>
          {errorMessage(new ApiError(409, "draft_version_conflict"))} ذخیرهٔ خودکار متوقف شد تا نسخهٔ دیگر بازنویسی نشود.
        </Alert>
      )}
      {blocked && (
        <Alert severity="warning" action={
          <Stack direction="row" gap={1}>
            <Button color="inherit" size="small" onClick={() => void submit(true)} disabled={submitting}>ثبت به‌عنوان گزارش جدید</Button>
            <Button color="inherit" size="small" onClick={() => { clearAllFor(uid); onReload(); }}>شروع فرم جدید</Button>
          </Stack>}>
          {errorMessage(new ApiError(404, "draft_gone"))} ممکن است همین گزارش قبلاً ثبت شده باشد. برای جلوگیری از گزارش تکراری، ثبت دوباره فقط با تأیید صریح شما انجام می‌شود.
        </Alert>
      )}
      {notice && <Alert severity="warning" onClose={() => setNotice(null)}>{notice}</Alert>}
      {prefill.waiting && (
        <Alert severity="warning" action={<Button color="inherit" size="small" onClick={prefill.keep}>ادامهٔ گزارش نیمه‌تمام</Button>}>
          یک گزارش نیمه‌تمام دارید و {prefill.episode !== null ? "درخواست قطعه" : "گزارش توقف"} باز نشد تا آن از بین نرود.
          {restore.kind === "server" || restore.kind === "local" ? " اگر آن را نمی‌خواهید، «دورانداختن پیش‌نویس» را بزنید." : " اول آن را ثبت کنید و بعد دوباره دکمهٔ توقف را بزنید."}
        </Alert>
      )}
      {fromReport.waiting && (
        <Alert severity="warning" action={<Button color="inherit" size="small" onClick={prefill.keep}>ادامهٔ گزارش نیمه‌تمام</Button>}>
          یک گزارش نیمه‌تمام دارید و درخواست قطعه باز نشد تا آن از بین نرود. اول آن را ثبت کنید یا دور بیندازید.
        </Alert>
      )}
      {typeNotices.map((n) => <Alert key={n} severity="info" onClose={() => setTypeNotices((l) => l.filter((x) => x !== n))}>{n}</Alert>)}

      {showChooser ? (
        <TypePicker types={types} value={form.typeId} lastUsedId={lastType} onChange={chooseType} error={issueOf("type")} />
      ) : (
        type && (
          <Paper variant="outlined" sx={{ p: 1.5 }}>
            <Stack direction="row" alignItems="center" justifyContent="space-between" gap={1}>
              <Box>
                <Typography variant="caption" color="text.secondary">نوع گزارش</Typography>
                <Typography sx={{ fontWeight: 600 }}>{type.name_fa}</Typography>
                <Typography variant="caption" color="text.secondary">{typeSummary(type)}</Typography>
              </Box>
              {!source && <Button onClick={() => setChangingType(true)}>تغییر نوع</Button>}
            </Stack>
          </Paper>
        )
      )}

      {type && !showChooser && (
        <>
          {source && (
            <Alert severity="info" action={<Button color="inherit" size="small" onClick={() => { prefill.keep(); patch({ source: null, groupId: "" }); }}>حذف ارتباط</Button>}>
              درخواست قطعه برای گزارش <Box component={RouterLink} to={`/reports/${source.id}`}>{source.number ? <Ltr>{source.number}</Ltr> : "مبنا"}</Box>
              {source.equipmentCode && <> · تجهیز <Ltr>{source.equipmentCode}</Ltr></>}
              {source.groupName && ` · گروه ${source.groupName}`}. تجهیز و گروه از همان گزارش می‌آید و قابل تغییر نیست.
            </Alert>
          )}

          {source ? null : equipmentVisible(type, form) ? (
            <EquipmentPicker locked={prefill.asked !== null && form.equipment?.id === prefill.asked} value={form.equipment} quick={boot.quick} optional={equipmentMode(type) !== "REQUIRED"} error={issueOf("equipment")}
              onChange={(e) => patch({ equipment: e, groupId: e ? "" : form.groupId, ...(e?.id !== form.equipment?.id ? { outcome: "", expectedEpisodeId: null, noticeOnly: false, causes: [], expectedCauses: null, actions: [], stop: EMPTY_STOP } : {}) })} />
          ) : equipmentMode(type) === "OPTIONAL" ? (
            <Box><Button variant="outlined" onClick={() => patch({ equipmentOpened: true })}>افزودن تجهیز - اختیاری</Button></Box>
          ) : null}

          {groupNeeded && !source && (
            <TextField select label="گروه" value={form.groupId} onChange={(e) => patch({ groupId: Number(e.target.value) })} error={!!issueOf("group")}
              helperText={issueOf("group") ?? "این گزارش بدون تجهیز ثبت می‌شود؛ گروه گزارش را مشخص کنید."}>
              {cfg.groups.map((g) => <MenuItem key={g.id} value={g.id}>{g.name} ({g.code})</MenuItem>)}
            </TextField>
          )}

          {eq && (
            <StopContext key={`${eq.id}:${openId ?? ""}:${stopReload}`} equipmentId={eq.id} groupId={eq.group_id} linksRequest={type?.kind === "MATERIAL_REQUEST"}
              onFileFailure={!isFailure(type) && failureType ? () => chooseType(failureType.id) : undefined} />
          )}

          {isFailure(type) && eq && (
            <FailureSection key={eq.id} ctrl={failure} outcome={form.outcome} role={role} groupId={eq.group_id} causes={form.causes} actions={form.actions}
              errors={{ outcome: issueOf("outcome"), causes: issueOf("causes"), actions: issueOf("actions") }}
              onOutcome={(outcome) => setForm((f) => {
                const next = { ...f, outcome, expectedEpisodeId: openId ?? null, laborOpened: f.laborOpened || laborVisible(type, f) };
                return withDefaultLabor(next, type, author, cfg.default_labor_minutes);
              })}
              noticeOnly={form.noticeOnly}
              onNoticeOnly={(noticeOnly) => setForm((f) => withDefaultLabor({ ...f, noticeOnly }, type, author, cfg.default_labor_minutes))}
              expectedCauses={form.expectedCauses} onChangeCauses={(causes, seen) => patch(causeEdit(causes, seen))}
              onCauses={(causes) => patch({ causes })} onActions={(actions) => patch({ actions })} />
          )}

          {isMonitoring(type) && (
            <FormControlLabel control={<Checkbox checked={form.timeUnknown} onChange={(e) => patch({ timeUnknown: e.target.checked })} />} label="ساعت نامشخص (فقط تاریخ)" />
          )}
          {isServerDated(type) ? <Typography variant="body2" color="text.secondary">تاریخ و ساعت گزارش، همان زمان ثبت آن است.</Typography> : <DateTimeField dateText={form.dateText} timeText={form.timeText} error={issueOf("datetime")} onChange={(v) => patch(v)} dateOnly={timeUnknown(type, form)}
            hint={isFailure(type) ? (isNotice(type, form) ? "زمان توقف تجهیز" : role === "OPEN" ? "شروع همین کار" : "شروع همین کار، نه شروع خرابی") : undefined}
            labels={isNotice(type, form) ? { group: "زمان شروع توقف", date: "تاریخ شروع توقف (شمسی)", time: "ساعت شروع توقف" } : undefined} />}
          {asksStop(type, form) && <StopStartField form={form} error={issueOf("stop")} onChange={(stop) => patch({ stop })} />}
          {sessionVisible(type, form) && !timeUnknown(type, form) && (
            <DateTimeField dateText={form.endDateText} timeText={form.endTimeText} error={issueOf("end")}
              labels={{ group: "پایان کار", date: "تاریخ پایان کار", time: "ساعت پایان کار" }}
              hint={role ? "الزامی؛ تاریخ خالی یعنی همان روز شروع" : "اختیاری؛ تاریخ خالی یعنی همان روز شروع"}
              onChange={(v) => patch({ endDateText: v.dateText, endTimeText: v.timeText })} />
          )}

          {shortStop && (
            <Alert severity="info" action={monitoringType && <Button color="inherit" size="small" onClick={() => chooseType(monitoringType.id)}>تغییر به پایش</Button>}>
              این توقف کوتاه‌تر از {toPersianDigits(String(cfg.failure_advisory_minutes))} دقیقه است. اگر تجهیز عملاً متوقف نشده، گزارش «پایش» مناسب‌تر است. ثبت همین گزارش هم مجاز است.
            </Alert>
          )}

          <TextField id="report-description" label="شرح گزارش" multiline minRows={4} value={form.description} onChange={(e) => patch({ description: e.target.value })}
            error={!!issueOf("description") || descLen > cfg.max_description_length}
            helperText={(
              <>
                {issueOf("description") && <span style={{ display: "block" }}>{issueOf("description")}</span>}
                <span style={{ display: "block" }}>{isRequest(type) ? "بنویسید این اقلام برای چه کاری لازم است." : isFailure(type) ? "بنویسید چه دیدید و چه کردید." : "موضوع را کوتاه و روشن بنویسید."}</span>
                {/* the counter stays visible next to an error: the author must see how much is too much */}
                <span style={{ display: "block" }}>
                  {toPersianDigits(String(descLen))} / {toPersianDigits(String(cfg.max_description_length))}
                  {descLen > cfg.max_description_length && ` — ${toPersianDigits(String(descLen - cfg.max_description_length))} نویسه بیش از حد مجاز`}
                </span>
              </>
            )} />

          {laborMode(type, form) === "OPTIONAL" && !form.laborOpened && (
            <Box><Button variant="outlined" onClick={openLabor}>اضافه کردن ساعات افراد - اختیاری</Button></Box>
          )}
          {laborVisible(type, form) && (
            <LaborSection mode={laborMode(type, form)} rows={form.labor} context={context} author={author} authorRemoved={form.authorRemoved} favorites={favorites} maxMinutes={cfg.max_participant_minutes}
              defaultMinutes={cfg.default_labor_minutes} maxParticipants={cfg.max_participants} error={laborIssues || undefined}
              onChange={(rows, removed) => patch({ labor: rows, authorRemoved: removed ? form.authorRemoved || removed.userId === author.id : form.authorRemoved && !rows.some((r) => r.userId === author.id) })} />
          )}

          {partsMode(type, form) !== "NONE" && (
            <PartLinesSection title={partLinesLabel(type.kind) + (partsMode(type, form) === "OPTIONAL" ? " - اختیاری" : "")} rows={partRows(form)}
              groupId={eq ? eq.group_id : form.groupId === "" ? null : form.groupId} reload={partsReload} error={issueOf("parts")}
              onChange={(parts) => patch({ parts })} />
          )}

          {hiddenLines.length > 0 && typeNotices.length === 0 && (
            <Alert severity="warning">
              این پیش‌نویس ردیف قطعه دارد که در این نوع گزارش ارسال نمی‌شود: {hiddenLines.map((r) => (r.isOther ? r.other.trim() : "قطعهٔ فهرست")).join("، ")}
            </Alert>
          )}

          {requestNotice && form.request && <Alert severity="info" onClose={() => setRequestNotice(null)}>{requestNotice}</Alert>}
          {form.request ? (
            <AttachedRequestSection request={form.request} eligible={attachable} place={requestPlace}
              groupId={eq ? eq.group_id : form.groupId === "" ? null : form.groupId} reload={partsReload} error={issues.filter((i) => i.field === "request").map((i) => i.message).join(" ") || undefined}
              onChange={(request) => patch({ request })} onDelete={() => (requestHasContent(form.request) ? setDeletingRequest(true) : removeRequest())} />
          ) : attachable && types.some(isRequest) ? (
            <Box><Button variant="outlined" onClick={() => patch({ request: { description: "", parts: [] } })}>افزودن درخواست قطعه - اختیاری</Button></Box>
          ) : null}

          {type.followup_mode === "OPTIONAL" && (
            <FormControlLabel control={<Checkbox checked={!!form.needsFollowup} onChange={(e) => patch({ needsFollowup: e.target.checked })} />}
              label="نیاز به پیگیری کارشناس یا مدیر دارد" />
          )}
          {type.followup_mode === "REQUIRED" && <Typography variant="body2" color="text.secondary">این گزارش تا اقدام کارشناس یا مدیر «در انتظار پیگیری» می‌ماند.</Typography>}

          <ErrorAlert error={serverError} />

          <Stack direction={{ xs: "column", sm: "row" }} gap={1.5} alignItems={{ sm: "center" }}>
            <Button type="submit" variant="contained" size="large" disabled={submitting || blocked}>ثبت گزارش</Button>
            <Button variant="outlined" startIcon={<SaveIcon />} disabled={submitting || blocked} onClick={() => {
              if (!draftRef.current && isBlank(formRef.current)) setNotice("برای ذخیرهٔ پیش‌نویس، شرح گزارش را بنویسید یا دست‌کم سه نفر یا سه ردیف قطعه ثبت کنید.");
              halted.current = false; void saveNow();
            }}>ذخیرهٔ پیش‌نویس</Button>
            <SaveStatus state={save} />
          </Stack>
        </>
      )}
      {showChooser && form.typeId === "" && <Typography variant="body2" color="text.secondary">بعد از انتخاب نوع، فرم مناسب همان نوع نمایش داده می‌شود.</Typography>}
      </Box>
      <FavoritesToast ctrl={favorites} />
    </Stack>
    {/* outside the form: a submit inside a dialog bubbles through the portal to any form around it */}
    <ConfirmDialog open={longAgo !== null} title="شروع توقف بیش از ۲۴ ساعت قبل"
      text={longAgo ? `شروع توقف ${formatJalaliDateTime(longAgo.from)} ثبت می‌شود. اصلاح آن فقط با مدیر است. درست است؟` : ""}
      onClose={() => setLongAgo(null)} onConfirm={async () => { void submit(longAgo?.force ?? false, true, longAgo?.withoutRequest); }} />
    <ConfirmDialog open={deletingRequest} title="حذف درخواست قطعه" text="شرح و اقلام این درخواست پاک می‌شود و برنمی‌گردد." confirmLabel="حذف" danger
      onClose={() => setDeletingRequest(false)} onConfirm={async () => removeRequest()} />
    <ConfirmDialog open={dropRequest !== null} title="ثبت بدون درخواست قطعه" confirmLabel="ثبت و حذف درخواست" danger
      text="این گزارش نمی‌تواند درخواست قطعه داشته باشد. اگر ثبت کنید، شرح و اقلام درخواست حذف می‌شود."
      onClose={() => setDropRequest(null)} onConfirm={async () => { void submit(dropRequest?.force ?? false, false, true); }} />
    </>
  );
}

function SaveStatus({ state }: { state: SaveState }) {
  if (state.kind === "saving") return <Chip size="small" label="در حال ذخیرهٔ پیش‌نویس…" />;
  if (state.kind === "saved") return <Chip size="small" color="success" variant="outlined" label={`پیش‌نویس ذخیره شد ${formatJalaliDateTime(state.at).split(" ")[1]}`} />;
  if (state.kind === "error") return <Chip size="small" color="error" variant="outlined" label={`ذخیرهٔ پیش‌نویس انجام نشد: ${errorMessage(state.error)}`} />;
  return null;
}
