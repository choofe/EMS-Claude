import { Alert, Box, Button, Chip, Paper, Stack, Typography } from "@mui/material";
import { Link as RouterLink } from "react-router-dom";
import { ApiError } from "../../api/http";
import { failureSummaryApi } from "../../api/resources";
import { ErrorAlert, Ltr, StatusChip } from "../../components/common";
import { stopReportPath } from "../report/useStopPrefill";
import { formatJalaliDateTime } from "../../lib/dates";
import { durationsText } from "../../lib/episodes";
import { useLoad } from "../../lib/useLoad";
import { EpisodeChips } from "./EpisodeChips";

const fa = (n: number) => n.toLocaleString("fa-IR");

/**
 * Failure state of one equipment (top of its page): state and counts, the running stop apart, then the last closed stops.
 * Every figure counts only what the viewer may see. A failed load must not break the reports below it.
 */
export function EquipmentFailureCard({ equipmentId, active, canFile = false }: { equipmentId: number; active?: boolean; canFile?: boolean }) {
  const { data, error } = useLoad(() => failureSummaryApi.equipment(equipmentId), [equipmentId]);
  if (error) return error instanceof ApiError && error.status === 404 ? null : <ErrorAlert error={error} />;
  if (!data || data.equipment.id !== equipmentId) return null;   // useLoad keeps the previous response while the next loads
  const open = data.open_episode;
  const stopped = data.state === "STOPPED";
  return (
    <Box sx={{ mb: 2 }} aria-label="وضعیت خرابی تجهیز" role="region">
      <Paper variant="outlined" sx={{ p: 1.5, mb: 1 }}>
        <Stack direction="row" gap={1} alignItems="center" flexWrap="wrap">
          <Typography variant="body2" fontWeight={600}><Ltr>{data.equipment.code}</Ltr></Typography>   {/* the server's identity of this card */}
          {active !== undefined && <StatusChip active={active} />}
          {stopped ? <Chip size="small" color="error" label="متوقف" /> : <Chip size="small" color="success" label="در حال کار" />}
          <Typography variant="body2">کل گزارش‌ها: {fa(data.report_count)}</Typography>
          <Typography variant="body2">توقف‌های بسته‌شده: {fa(data.closed_count)}</Typography>
        </Stack>
      </Paper>
      {stopped && (
        <Paper variant="outlined" sx={{ p: 1.5, mb: 1, borderColor: "error.main" }}>
          <Typography variant="subtitle2" component="h2">توقف جاری</Typography>
          {open ? (
            <>
              <Typography variant="body2">از {formatJalaliDateTime(open.started_at)} · {durationsText(open)} · <RouterLink to={`/episodes/${open.id}`}>جزئیات توقف</RouterLink></Typography>
              <EpisodeChips chips={open.causes} />
            </>
          ) : <Typography variant="body2" color="text.secondary">جزئیات این توقف برای شما قابل نمایش نیست.</Typography>}
          {canFile && <Button size="small" variant="outlined" sx={{ mt: 1 }} component={RouterLink} to={stopReportPath(data.equipment.id)}>افزودن گزارش فعالیت/رفع</Button>}
        </Paper>
      )}
      {data.recent_closed.length > 0 ? (
        <Paper variant="outlined" sx={{ p: 1.5 }}>
          <Typography variant="subtitle2" component="h2">
            {data.closed_count > data.recent_closed.length ? `${fa(data.recent_closed.length)} توقف آخر` : "توقف‌های قبلی"}
          </Typography>
          <Stack gap={0.5} sx={{ mt: 0.5 }}>
            {data.recent_closed.map((ep) => (
              <Stack key={ep.id} direction="row" gap={1} alignItems="center" flexWrap="wrap">
                <RouterLink to={`/episodes/${ep.id}`}>{formatJalaliDateTime(ep.started_at)}</RouterLink>
                <Typography variant="body2">{durationsText(ep)}</Typography>
                <EpisodeChips chips={ep.causes} />
              </Stack>
            ))}
          </Stack>
        </Paper>
      ) : !stopped && <Alert severity="info" icon={false}>توقفی برای نمایش ثبت نشده است.</Alert>}
    </Box>
  );
}
