import { Alert, Button, Chip, Paper, Stack, Typography } from "@mui/material";
import { Link as RouterLink } from "react-router-dom";
import { failureSummaryApi } from "../../api/resources";
import { Ltr } from "../../components/common";
import { stopReportPath } from "../report/useStopPrefill";
import { formatJalaliDateTime } from "../../lib/dates";
import { downtimeText } from "../../lib/episodes";
import { useLoad } from "../../lib/useLoad";
import { EpisodeChips } from "./EpisodeChips";

/**
 * Failure state of one equipment (shown above its history): working / stopped since…, and its last episodes the viewer may
 * see. A failed load is silent: the history below must keep working without it.
 */
export function EquipmentFailureCard({ equipmentId, canFile = false }: { equipmentId: number; canFile?: boolean }) {
  const { data } = useLoad(() => failureSummaryApi.equipment(equipmentId).catch(() => null), [equipmentId]);
  if (!data || data.equipment.id !== equipmentId) return null;   // useLoad keeps the previous response while the next loads
  const open = data.open_episode;
  return (
    <Paper variant="outlined" sx={{ p: 1.5, mb: 1.5 }} aria-label="وضعیت خرابی تجهیز">
      <Stack direction="row" gap={1} alignItems="center" flexWrap="wrap">
        <Typography variant="body2" fontWeight={600}><Ltr>{data.equipment.code}</Ltr></Typography>   {/* the server's identity of this card, not the URL's label */}
        {data.state === "OK" ? <Chip size="small" color="success" label="در حال کار" /> : <Chip size="small" color="error" label="متوقف" />}
        {open && <Typography variant="body2">از {formatJalaliDateTime(open.started_at)} ({downtimeText(open)}) · <RouterLink to={`/episodes/${open.id}`}>جزئیات توقف</RouterLink></Typography>}
        {data.state === "STOPPED" && !open && <Typography variant="body2" color="text.secondary">جزئیات این توقف برای شما قابل نمایش نیست.</Typography>}
        {data.state === "STOPPED" && canFile && <Button size="small" variant="outlined" component={RouterLink} to={stopReportPath(data.equipment.id)}>افزودن گزارش فعالیت/رفع</Button>}
      </Stack>
      {data.recent_closed.length > 0 && (
        <Stack gap={0.5} sx={{ mt: 1 }}>
          <Typography variant="caption" color="text.secondary">آخرین توقف‌ها</Typography>
          {data.recent_closed.map((ep) => (
            <Stack key={ep.id} direction="row" gap={1} alignItems="center" flexWrap="wrap">
              <RouterLink to={`/episodes/${ep.id}`}>{formatJalaliDateTime(ep.started_at)}</RouterLink>
              <Typography variant="body2">{downtimeText(ep)}</Typography>
              <EpisodeChips chips={ep.causes} />
            </Stack>
          ))}
        </Stack>
      )}
      {data.recent_closed.length === 0 && data.state === "OK" && <Alert severity="info" sx={{ mt: 1 }} icon={false}>توقفی برای نمایش ثبت نشده است.</Alert>}
    </Paper>
  );
}
