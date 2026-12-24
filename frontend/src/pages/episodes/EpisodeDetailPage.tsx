import { Fragment, useEffect, useState } from "react";
import { Alert, Button, Chip, Divider, Paper, Stack, Table, TableBody, TableCell, TableHead, TableRow, Typography } from "@mui/material";
import { Link as RouterLink, useParams } from "react-router-dom";
import { failureSummaryApi } from "../../api/resources";
import { useAuth } from "../../auth/AuthProvider";
import { ErrorAlert, Loading, Ltr, PageHeader } from "../../components/common";
import { canReport } from "../../lib/access";
import { stopReportPath } from "../report/useStopPrefill";
import { formatEventTime, formatJalaliDateTime } from "../../lib/dates";
import { downtimeText, failureText, ROLE_LABEL } from "../../lib/episodes";
import { formatMinutes } from "../../lib/labor";
import { useLoad } from "../../lib/useLoad";
import { EpisodeChips } from "./EpisodeChips";
import { ReportDescriptionDialog } from "./ReportDescriptionDialog";

const Field = ({ label, children }: { label: string; children: React.ReactNode }) => (
  <Stack direction="row" gap={1} sx={{ py: 0.5 }}><Typography color="text.secondary" sx={{ minWidth: 110 }}>{label}</Typography><Typography component="div">{children}</Typography></Stack>
);

/**
 * One failure episode: its times, causes/actions and its reports in time order. A report row shows only its start and its
 * creator (plus number and role); a colleague's report (restricted for a USER) opens as a description-only dialog, any
 * other report links to its full detail. The episode's total labor appears only when the server sends it.
 */
export function EpisodeDetailPage() {
  const id = Number(useParams().id);
  const { user } = useAuth();
  const valid = Number.isInteger(id) && id > 0;
  const { data, error, loading } = useLoad(() => (valid ? failureSummaryApi.episode(id) : Promise.reject(new Error("bad id"))), [id]);
  const [openReport, setOpenReport] = useState<number | null>(null);
  useEffect(() => setOpenReport(null), [id]);   // a selection belongs to the episode that supplied it
  const e = data && data.id === id && !error ? data : null;   // `useLoad` keeps the last data after a failed reload: never show it as current
  const back = <Button component={RouterLink} to="/stopped">تجهیزات متوقف</Button>;
  if (!valid) return <><PageHeader title="توقف" actions={back} /><Alert severity="error">توقف پیدا نشد یا اجازهٔ دیدن آن را ندارید.</Alert></>;
  if (loading || (!e && !error)) return <Loading />;
  if (!e) return <><PageHeader title="توقف" actions={back} /><ErrorAlert error={error} /></>;

  return (
    <>
      <PageHeader title={`توقف ${e.equipment.code}`} actions={back} />
      <Paper variant="outlined" sx={{ p: 2 }}>
        <Stack direction="row" gap={1} sx={{ mb: 1 }}>
          <Chip size="small" color={e.is_open ? "error" : "success"} label={e.is_open ? "متوقف" : "رفع‌شده"} />
        </Stack>
        <Field label="تجهیز"><Button component={RouterLink} to={`/equipment/${e.equipment.id}`} size="small" sx={{ minWidth: 0 }}><Ltr>{e.equipment.code}</Ltr></Button></Field>
        <Field label="گروه">{e.group.name}</Field>
        <Field label="شروع توقف">{formatJalaliDateTime(e.started_at)}{e.start_entered_at_restore ? " (هنگام رفع ثبت شده)" : ""}</Field>
        <Field label="پایان توقف">{e.ended_at ? formatJalaliDateTime(e.ended_at) : "—"}</Field>
        <Field label="مدت خرابی">{failureText(e)}</Field>
        <Field label="توقف در ساعت کاری">{downtimeText(e)}</Field>
        <Field label="عامل"><EpisodeChips chips={e.causes} /></Field>
        <Field label="اقدام رفع"><EpisodeChips chips={e.actions} /></Field>
        {e.person_minutes_total !== null && <Field label="جمع ساعت کار">{formatMinutes(e.person_minutes_total)}</Field>}
        {e.is_open && canReport(user) && <Button variant="contained" sx={{ mt: 1 }} component={RouterLink} to={stopReportPath(e.equipment.id)}>افزودن گزارش فعالیت/رفع</Button>}
        <Divider sx={{ my: 1.5 }} />
        <Typography variant="subtitle2" gutterBottom>گزارش‌های این توقف</Typography>
        {e.reports_complete === false && <Alert severity="info" sx={{ mb: 1 }}>برخی گزارش‌های این توقف برای شما قابل نمایش نیست.</Alert>}
        {!e.reports || e.reports.length === 0 ? <Typography color="text.secondary">گزارشی برای نمایش نیست.</Typography> : (
          <Table size="small">
            <TableHead><TableRow><TableCell>گزارش</TableCell><TableCell>نقش</TableCell><TableCell>شروع</TableCell><TableCell>ثبت‌کننده</TableCell></TableRow></TableHead>
            <TableBody>
              {e.reports.map((r) => (
                <Fragment key={r.id}>
                <TableRow hover>
                  <TableCell>
                    {r.restricted
                      ? <Button size="small" sx={{ minWidth: 0 }} onClick={() => setOpenReport(r.id)}><Ltr>{r.report_number}</Ltr></Button>
                      : <Button size="small" sx={{ minWidth: 0 }} component={RouterLink} to={`/reports/${r.id}`}><Ltr>{r.report_number}</Ltr></Button>}
                  </TableCell>
                  <TableCell>{ROLE_LABEL[r.episode_role] ?? r.episode_role}</TableCell>
                  <TableCell>{formatEventTime(r.event_datetime, r.time_unknown)}</TableCell>
                  <TableCell>{r.creator.full_name}</TableCell>
                </TableRow>
                {!!r.overlaps_with?.length && (
                  <TableRow>
                    <TableCell colSpan={4}>
                      <Alert severity="warning" variant="outlined">
                        برای بررسی: زمان این گزارش با {r.overlaps_with.map((o, i) => <Fragment key={o.id}>{i > 0 ? "، " : "گزارش "}<Ltr>{o.report_number}</Ltr></Fragment>)} هم‌پوشانی دارد.
                      </Alert>
                    </TableCell>
                  </TableRow>
                )}
                </Fragment>
              ))}
            </TableBody>
          </Table>
        )}
      </Paper>
      {openReport !== null && <ReportDescriptionDialog reportId={openReport} onClose={() => setOpenReport(null)} />}
    </>
  );
}
