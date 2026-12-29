import { Button, Dialog, DialogActions, DialogContent, DialogTitle, Divider, Typography } from "@mui/material";
import { Link as RouterLink } from "react-router-dom";
import { failureSummaryApi } from "../../api/resources";
import { ErrorAlert, Loading, Ltr } from "../../components/common";
import { toPersianDigits } from "../../lib/dates";
import { inRequestsText, lineText, sumRequestLines, summedText } from "../../lib/parts";
import { useLoad } from "../../lib/useLoad";

/** Everything already asked for this stop, added up, so nobody files the same request twice. */
export function EpisodeRequestsDialog({ episodeId, onClose }: { episodeId: number; onClose: () => void }) {
  const { data, error, loading } = useLoad(() => failureSummaryApi.requests(episodeId), [episodeId]);
  const { listed, other } = sumRequestLines(data ?? []);
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="sm" aria-labelledby="stop-requests-title">
      <DialogTitle id="stop-requests-title">درخواست‌های قطعهٔ این توقف</DialogTitle>
      <DialogContent dividers>
        <ErrorAlert error={error} />
        {loading && !data ? <Loading /> : data && (data.length === 0 ? <Typography color="text.secondary">درخواستی ثبت نشده است.</Typography> : (
          <>
            {listed.length > 0 && <Typography variant="subtitle2">جمع قطعات فهرست</Typography>}
            {listed.map((l) => (
              <Typography key={l.key}>{summedText(l)} <Typography component="span" variant="body2" color="text.secondary">
                ({inRequestsText(l.requests)}{l.done > 0 ? `، ${toPersianDigits(String(l.done))} مورد پیگیری‌شده` : ""})
              </Typography></Typography>
            ))}
            {other.length > 0 && <Typography variant="subtitle2" sx={{ mt: 2 }}>سایر (جمع زده نمی‌شود)</Typography>}
            {other.map((o, i) => (
              <Typography key={i}>{lineText(o.line)} <Typography component="span" variant="body2" color="text.secondary">
                ({o.request.creator.full_name}{o.request.followup_done ? "، پیگیری‌شده" : ""})
              </Typography></Typography>
            ))}
            <Divider sx={{ my: 1.5 }} />
            {data.map((q) => (
              <Typography key={q.id} variant="body2">
                <RouterLink to={`/reports/${q.id}`}><Ltr>{q.report_number}</Ltr></RouterLink> · {q.creator.full_name}{q.followup_done ? " · پیگیری‌شده" : ""}
              </Typography>
            ))}
          </>
        ))}
      </DialogContent>
      <DialogActions><Button onClick={onClose}>بستن</Button></DialogActions>
    </Dialog>
  );
}
