import { Alert, Button, Dialog, DialogActions, DialogContent, DialogTitle, Typography } from "@mui/material";
import { Link as RouterLink } from "react-router-dom";
import { reportsApi } from "../../api/resources";
import { ErrorAlert, Loading, Ltr } from "../../components/common";
import { formatMinutes } from "../../lib/labor";
import { useLoad } from "../../lib/useLoad";
import { sourceRequestPath } from "../report/useStopPrefill";
import { PartLinesList } from "../reports/PartLinesList";

/**
 * A colleague's report as a USER may see it: the DESCRIPTION and part lines only (the server already withholds everything else).
 * If he took part, a footnote states his own recorded minutes.
 */
export function ReportDescriptionDialog({ reportId, onClose }: { reportId: number; onClose: () => void }) {
  const { data, error, loading } = useLoad(() => reportsApi.detail(reportId), [reportId]);
  const mine = data?.participants.find((p) => p.is_me);
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="sm" aria-labelledby="desc-title">
      <DialogTitle id="desc-title">{data ? <>شرح گزارش <Ltr>{data.report_number}</Ltr></> : "شرح گزارش"}</DialogTitle>
      <DialogContent dividers>
        <ErrorAlert error={error} />
        {loading && !data ? <Loading /> : data && (
          <>
            <Typography sx={{ whiteSpace: "pre-wrap" }}>{data.description}</Typography>
            <PartLinesList report={data} />
            {mine && <Alert severity="info" sx={{ mt: 2 }}>برای شما {formatMinutes(mine.minutes)} کار در این گزارش ثبت شده است.</Alert>}
          </>
        )}
      </DialogContent>
      <DialogActions>
        {data?.can_request && <Button variant="contained" component={RouterLink} to={sourceRequestPath(data.id)}>درخواست قطعه روی این گزارش</Button>}
        <Button onClick={onClose}>بستن</Button>
      </DialogActions>
    </Dialog>
  );
}
