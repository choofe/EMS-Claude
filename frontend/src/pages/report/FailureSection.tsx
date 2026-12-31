import { useEffect, useState } from "react";
import { Alert, Button, Checkbox, FormControl, FormControlLabel, FormHelperText, FormLabel, Radio, RadioGroup, Stack } from "@mui/material";
import { reportsApi } from "../../api/resources";
import type { FailureOutcome, FailureState } from "../../api/types";
import { ErrorAlert, Loading } from "../../components/common";
import { formatJalaliDateTime } from "../../lib/dates";
import { useLoad } from "../../lib/useLoad";
import { FailureHelp } from "./FailureHelp";
import { causeOptions, chipsOf, TagPicker } from "./TagPicker";
import { needsAction, needsCause, type Chip, type FailureRole } from "./reportForm";

/** The equipment's open stop as the server sees it now. `state` is null until it is known for THIS equipment. */
export function useFailureState(equipmentId: number | null) {
  const load = useLoad(async () => (equipmentId === null ? null : reportsApi.failureState(equipmentId)), [equipmentId]);
  const state: FailureState | null = !load.loading && !load.error && load.data?.equipment_id === equipmentId ? load.data : null;
  return { state, loading: load.loading, error: load.error, reload: load.reload };
}

const LABELS = {
  open: { STOPPED: "ادامه کار روی خرابی موجود", RESTORED: "رفع خرابی و راه‌اندازی تجهیز" },
  running: { STOPPED: "شروع توقف جدید", RESTORED: "رفع خرابی در همین گزارش" },
};

export function FailureSection(p: {
  ctrl: ReturnType<typeof useFailureState>; outcome: FailureOutcome | ""; role: FailureRole | null; groupId: number;
  causes: Chip[]; actions: Chip[]; noticeOnly: boolean; onNoticeOnly: (v: boolean) => void; errors: { outcome?: string; causes?: string; actions?: string };
  expectedCauses?: Chip[] | null;
  onOutcome: (o: FailureOutcome) => void; onCauses: (v: Chip[]) => void; onChangeCauses: (v: Chip[], seen: Chip[]) => void; onActions: (v: Chip[]) => void;
}) {
  const { state, error, loading, reload } = p.ctrl;
  const lists = useLoad(() => Promise.all([reportsApi.failureTypes(p.groupId), reportsApi.restoreActions(p.groupId)]), [p.groupId]);
  const [changed, setChanged] = useState(false);
  useEffect(() => { if (!p.outcome) setChanged(false); }, [p.outcome]);
  if (error) return <Stack gap={1}><ErrorAlert error={error} />{p.errors.outcome && <Alert severity="error">{p.errors.outcome}</Alert>}<Button onClick={reload}>تلاش دوباره</Button></Stack>;
  if (loading || !state) return <Loading />;
  const open = state.open_episode;
  const labels = open ? LABELS.open : LABELS.running;
  const [causeItems, actionItems] = lists.data ?? [];
  return (
    <Stack gap={2}>
      {open && <Alert severity="warning">این تجهیز از {formatJalaliDateTime(open.started_at)} متوقف است.</Alert>}
      <FormControl error={!!p.errors.outcome}>
        <Stack direction="row" alignItems="center" gap={0.5}>
          <FormLabel id="failure-outcome">وضعیت تجهیز بعد از این کار</FormLabel>
          <FailureHelp stopped={!!open} />
        </Stack>
        <RadioGroup aria-labelledby="failure-outcome" value={p.outcome}
          onChange={(e) => { setChanged(p.outcome !== ""); p.onOutcome(e.target.value as FailureOutcome); }}>
          <FormControlLabel value="STOPPED" control={<Radio />} label={labels.STOPPED} />
          <FormControlLabel value="RESTORED" control={<Radio />} label={labels.RESTORED} />
        </RadioGroup>
        {p.errors.outcome && <FormHelperText>{p.errors.outcome}</FormHelperText>}
      </FormControl>
      {changed && (
        <Alert severity="info">
          {p.outcome === "RESTORED" ? "گزینهٔ «رفع خرابی» را انتخاب کردید. اگر تجهیز هنوز متوقف است، انتخاب را برگردانید." : "تجهیز متوقف ثبت می‌شود. اگر کار می‌کند، انتخاب را برگردانید."}
        </Alert>
      )}
      {p.role === "OPEN" && (
        <div>
          <FormControlLabel control={<Checkbox checked={p.noticeOnly} onChange={(e) => p.onNoticeOnly(e.target.checked)} />} label="فقط اعلام توقف" />
          <FormHelperText>{p.noticeOnly ? "بدون پایان کار و ساعت افراد ثبت می‌شود." : "اگر کاری انجام نشده و فقط توقف را خبر می‌دهید، این گزینه را بزنید."}</FormHelperText>
        </div>
      )}
      {lists.error !== null && lists.error !== undefined && <Stack gap={1}><ErrorAlert error={lists.error} /><Button onClick={lists.reload}>دریافت دوبارهٔ فهرست‌ها</Button></Stack>}
      {needsCause(p.role) && <TagPicker label="عامل خرابی" mainLabel="عامل اصلی" items={causeItems} value={p.causes} onChange={p.onCauses} error={p.errors.causes} />}
      {p.role === "RESTORE" && open && (
        <div>
          <TagPicker label="عامل خرابی" mainLabel="عامل اصلی" items={causeOptions(causeItems, open.cause_group_id, open.causes ?? [])} error={p.errors.causes}
            value={p.expectedCauses ? p.causes : chipsOf(open.causes ?? [])}
            onChange={(v) => p.onChangeCauses(v, p.expectedCauses ?? chipsOf(open.causes ?? []))} />
          <FormHelperText>عامل ثبت‌شدهٔ این توقف است؛ اگر درست نیست تغییرش دهید.</FormHelperText>
        </div>
      )}
      {needsAction(p.role) && <TagPicker label="اقدام رفع خرابی" mainLabel="اقدام اصلی" items={actionItems} value={p.actions} onChange={p.onActions} error={p.errors.actions} />}
    </Stack>
  );
}
