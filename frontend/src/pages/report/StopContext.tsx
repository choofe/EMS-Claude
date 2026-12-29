import { Alert, Button, Stack, Typography } from "@mui/material";
import { failureSummaryApi } from "../../api/resources";
import { Ltr } from "../../components/common";
import { formatEventTime, formatJalaliDateTime } from "../../lib/dates";
import { durationsText, ROLE_LABEL } from "../../lib/episodes";
import { useLoad } from "../../lib/useLoad";
import { EpisodeChips } from "../episodes/EpisodeChips";

const LATEST = 2;

/**
 * Shown when the chosen equipment is stopped: when it stopped, the report that opened the stop and the latest work on it,
 * each only as far as the server lets this viewer see it. Information only: a failed load shows nothing.
 * `linksRequest`: a material request, which the server attaches to the stop.
 * `onFileFailure` is given for the other kinds, which never attach.
 */
export function StopContext({ equipmentId, groupId, linksRequest, onFileFailure }: { equipmentId: number; groupId: number; linksRequest?: boolean; onFileFailure?: () => void }) {
  const { data } = useLoad(() => failureSummaryApi.equipment(equipmentId).catch(() => null), [equipmentId]);
  if (!data || data.equipment.id !== equipmentId || data.state !== "STOPPED") return null;
  const open = data.open_episode;
  const reports = open?.reports ?? [];
  const shown = [...reports.filter((r) => r.episode_role === "OPEN"), ...reports.filter((r) => r.episode_role !== "OPEN").slice(-LATEST)];
  return (
    <Alert severity="warning" icon={false} aria-label="توقف جاری تجهیز">
      <Stack gap={0.75}>
        <Typography variant="body2" fontWeight={600}>
          <Ltr>{data.equipment.code}</Ltr> متوقف است{open ? ` · از ${formatJalaliDateTime(open.started_at)} · ${durationsText(open)}` : ""}
        </Typography>
        {!open && <Typography variant="body2">جزئیات این توقف برای شما قابل نمایش نیست.</Typography>}
        {open && <EpisodeChips chips={open.causes} />}
        {shown.map((r) => (
          <Typography key={r.id} variant="body2">
            {ROLE_LABEL[r.episode_role] ?? r.episode_role} · <Ltr>{r.report_number}</Ltr> · {formatEventTime(r.event_datetime, r.time_unknown)} · {r.creator.full_name}: {r.description_summary}
          </Typography>
        ))}
        {/* a stop of another group (equipment moved while stopped) takes no request of this one */}
        {linksRequest && open?.group.id === groupId && <Typography variant="caption">این درخواست پس از ثبت به همین توقف وصل می‌شود.</Typography>}
        {!linksRequest && onFileFailure && (
          <>
            <Typography variant="caption">این نوع گزارش به توقف وصل نمی‌شود. برای ثبت کار روی خرابی یا رفع آن، گزارش خرابی ثبت کنید.</Typography>
            <Button variant="outlined" color="inherit" size="small" sx={{ alignSelf: "flex-start" }} onClick={onFileFailure}>تغییر به گزارش خرابی</Button>
          </>
        )}
      </Stack>
    </Alert>
  );
}
