import { useEffect, useState } from "react";
import { Alert, Button, Chip, Divider, Paper, Stack, Table, TableBody, TableCell, TableHead, TableRow, Typography } from "@mui/material";
import { Link as RouterLink, useParams } from "react-router-dom";
import { failureSummaryApi } from "../../api/resources";
import { useAuth } from "../../auth/AuthProvider";
import { ErrorAlert, Loading, Ltr, PageHeader } from "../../components/common";
import { canReport } from "../../lib/access";
import { stopReportPath, stopRequestPath } from "../report/useStopPrefill";
import { formatEventTime, formatJalaliDateTime, toPersianDigits } from "../../lib/dates";
import { downtimeText, failureText, ROLE_LABEL } from "../../lib/episodes";
import { formatMinutes } from "../../lib/labor";
import { useLoad } from "../../lib/useLoad";
import { CauseDialog } from "./CauseDialog";
import { EpisodeChips } from "./EpisodeChips";
import { OverlapMark } from "./OverlapMark";
import { ReportDescriptionDialog } from "./ReportDescriptionDialog";
import { EpisodeRequestsDialog } from "./EpisodeRequestsDialog";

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
  const { data, error, loading, reload } = useLoad(() => (valid ? failureSummaryApi.episode(id) : Promise.reject(new Error("bad id"))), [id]);
  const [openReport, setOpenReport] = useState<number | null>(null);
  const [showRequests, setShowRequests] = useState(false);
  const [editCauses, setEditCauses] = useState(false);
  useEffect(() => { setOpenReport(null); setShowRequests(false); setEditCauses(false); }, [id]);   // a selection belongs to the episode that supplied it
  const e = data && data.id === id && !error ? data : null;   // `useLoad` keeps the last data after a failed reload: never show it as current
  const back = <Button component={RouterLink} to="/stopped">تجهیزات متوقف</Button>;
  if (!valid) return <><PageHeader title="توقف" actions={back} /><Alert severity="error">توقف پیدا نشد یا اجازهٔ دیدن آن را ندارید.</Alert></>;
  if (loading || (!e && !error)) return <Loading />;
  if (!e) return <><PageHeader title="توقف" actions={back} /><ErrorAlert error={error} /></>;

  const requestCount = e.reports?.filter((r) => r.episode_role === "REQUEST").length ?? 0;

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
        <Field label="عامل">
          <EpisodeChips chips={e.causes} />
          {e.can_edit_causes && <Button size="small" onClick={() => setEditCauses(true)}>تغییر عامل</Button>}
        </Field>
        <Field label="اقدام رفع"><EpisodeChips chips={e.actions} /></Field>
        {e.person_minutes_total !== null && <Field label="جمع ساعت کار">{formatMinutes(e.person_minutes_total)}</Field>}
        {e.is_open && canReport(user) && (
          <Stack direction="row" gap={1} flexWrap="wrap" sx={{ mt: 1 }}>
            <Button variant="contained" component={RouterLink} to={stopReportPath(e.equipment.id)}>افزودن گزارش فعالیت/رفع</Button>
            <Button variant="outlined" component={RouterLink} to={stopRequestPath(e.equipment.id, e.id)}>درخواست قطعه</Button>
          </Stack>
        )}
        {requestCount > 0 && (
          <Button sx={{ mt: 1 }} variant="outlined" onClick={() => setShowRequests(true)}>دیدن درخواست‌های قطعه ({toPersianDigits(String(requestCount))})</Button>
        )}
        <Divider sx={{ my: 1.5 }} />
        <Typography variant="subtitle2" gutterBottom>گزارش‌های این توقف</Typography>
        {e.reports_complete === false && <Alert severity="info" sx={{ mb: 1 }}>برخی گزارش‌های این توقف برای شما قابل نمایش نیست.</Alert>}
        {!e.reports || e.reports.length === 0 ? <Typography color="text.secondary">گزارشی برای نمایش نیست.</Typography> : (
          <Table size="small">
            <TableHead><TableRow><TableCell>گزارش</TableCell><TableCell>نقش</TableCell><TableCell>شروع</TableCell><TableCell>ثبت‌کننده</TableCell></TableRow></TableHead>
            <TableBody>
              {e.reports.map((r) => (
                <TableRow key={r.id} hover>
                  <TableCell>
                    {r.restricted
                      ? <Button size="small" sx={{ minWidth: 0 }} onClick={() => setOpenReport(r.id)}><Ltr>{r.report_number}</Ltr></Button>
                      : <Button size="small" sx={{ minWidth: 0 }} component={RouterLink} to={`/reports/${r.id}`} state={{ fromStop: true }}><Ltr>{r.report_number}</Ltr></Button>}
                    {!!r.overlaps_with?.length && <OverlapMark others={r.overlaps_with} />}
                  </TableCell>
                  <TableCell>{ROLE_LABEL[r.episode_role] ?? r.episode_role}</TableCell>
                  <TableCell>{formatEventTime(r.event_datetime, r.time_unknown)}</TableCell>
                  <TableCell>{r.creator.full_name}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Paper>
      {editCauses && <CauseDialog episode={e} onClose={() => setEditCauses(false)} onDone={() => { setEditCauses(false); reload(); }} />}
      {showRequests && <EpisodeRequestsDialog episodeId={e.id} onClose={() => setShowRequests(false)} />}
      {openReport !== null && <ReportDescriptionDialog reportId={openReport} onClose={() => setOpenReport(null)} />}
    </>
  );
}
