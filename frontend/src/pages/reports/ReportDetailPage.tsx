import { useEffect, useState } from "react";
import { Alert, Button, Chip, Divider, Paper, Stack, Table, TableBody, TableCell, TableHead, TableRow, Typography } from "@mui/material";
import LockIcon from "@mui/icons-material/LockOutlined";
import { Link as RouterLink, useLocation, useParams } from "react-router-dom";
import { reportsApi } from "../../api/resources";
import { useAuth } from "../../auth/AuthProvider";
import { ErrorAlert, Loading, Ltr, PageHeader } from "../../components/common";
import { formatEventTime, formatJalaliDateTime } from "../../lib/dates";
import { formatMinutes } from "../../lib/labor";
import { useLoad } from "../../lib/useLoad";
import { CopyReportButton } from "./CopyReportButton";
import { TypeChip } from "./TypeChip";
import { FollowupSection } from "./FollowupSection";
import { PartLinesList } from "./PartLinesList";
import { LinkedReports } from "./LinkedReports";
import { sourceRequestPath } from "../report/useStopPrefill";
import type { ReportDetail } from "../../api/types";
import { GeneralChip } from "./ReportsListPage";

const Field = ({ label, children }: { label: string; children: React.ReactNode }) => (
  <Stack direction="row" gap={1} sx={{ py: 0.5 }}><Typography color="text.secondary" sx={{ minWidth: 110 }}>{label}</Typography><Typography component="div">{children}</Typography></Stack>
);

/**
 * Load the report identified by the route and render its details with initially collapsed labor rows.
 * Invalid IDs and load failures render errors; an empty labor list is described as empty only when complete.
 */
export function ReportDetailPage() {
  const id = Number(useParams().id);
  const valid = Number.isInteger(id) && id > 0;
  const { user } = useAuth();
  const fromStop = (useLocation().state as { fromStop?: boolean } | null)?.fromStop === true;
  const { data, error, loading } = useLoad(() => (valid ? reportsApi.detail(id) : Promise.reject(new Error("bad id"))), [id]);

  useEffect(() => setMarked(null), [id]);
  const [laborOpenFor, setLaborOpenFor] = useState<number | null>(null);   // collapsed by default, per report
  const laborOpen = laborOpenFor === id;
  const [marked, setMarked] = useState<ReportDetail | null>(null); // the server's answer to the last follow-up mark
  const r = marked?.id === id ? marked : data && data.id === id ? data : null; // never show the previous report under a new URL
  const back = <Button component={RouterLink} to="/reports">بازگشت به فهرست</Button>;
  if (!valid) return <><PageHeader title="گزارش" actions={back} /><Alert severity="error">گزارش پیدا نشد یا اجازهٔ دیدن آن را ندارید.</Alert></>;
  if (loading || (!r && !error)) return <Loading />;   // also the first render after the id changed (before the loader effect runs)
  if (!r) return <><PageHeader title="گزارش" actions={back} /><ErrorAlert error={error} /></>;

  // A request on a COLLEAGUE's failure report starts from the stop page, where the earlier requests can be checked first.
  // A topic has no stop page of its own, so it keeps the button. A screen rule only: the server decides who may file.
  // A stop the viewer cannot see (equipment moved to another group) offers no other route, so the button stays.
  const offerRequest = r.can_request && (fromStop || r.report_type.kind !== "FAILURE" || r.creator.id === user?.id || !r.failure?.episode_id);

  return (
    <>
      <PageHeader title={`گزارش ${r.report_number}`} actions={<>
        {offerRequest && <Button variant="contained" size="small" component={RouterLink} to={sourceRequestPath(r.id)}>درخواست قطعه</Button>}
        {r.failure?.episode_id && <Button variant="outlined" size="small" component={RouterLink} to={`/episodes/${r.failure.episode_id}`}>صفحهٔ توقف</Button>}
        <CopyReportButton key={r.id} report={r} />{back}
      </>} />
      <Paper variant="outlined" sx={{ p: 2 }}>
        <Stack direction="row" gap={1} flexWrap="wrap" sx={{ mb: 1 }}>
          {r.is_general && <GeneralChip />}
          <TypeChip type={r.report_type} />
          {r.is_locked && <Chip size="small" icon={<LockIcon />} label={`قفل‌شده ${formatJalaliDateTime(r.locked_at)}`} />}
        </Stack>
        <Field label="شمارهٔ گزارش"><Ltr>{r.report_number}</Ltr></Field>
        <Field label="گروه">{r.group.name} (<Ltr>{r.group.code}</Ltr>)</Field>
        <Field label="تجهیز">{r.equipment ? <Button component={RouterLink} to={`/equipment/${r.equipment.id}`} size="small" sx={{ minWidth: 0 }}><Ltr>{r.equipment.code}</Ltr></Button> : "—"}</Field>
        <Field label="زمان رخداد">{formatEventTime(r.event_datetime, r.time_unknown)}</Field>
        {r.created_at && <Field label="زمان ثبت">{formatJalaliDateTime(r.created_at)}</Field>}
        <Field label="ثبت‌کننده">{r.creator.full_name}</Field>
        <Divider sx={{ my: 1.5 }} />
        <Typography variant="subtitle2" gutterBottom>شرح</Typography>
        <Typography sx={{ whiteSpace: "pre-wrap" }}>{r.description}</Typography>
        <PartLinesList report={r} />
        <LinkedReports report={r} />
        <FollowupSection key={r.id} report={r} onChange={setMarked} />
        {(r.participants.length > 0 || r.participants_complete) && (
          <>
            <Divider sx={{ my: 1.5 }} />
            {r.participants.length === 0 ? (
              <Typography color="text.secondary">برای این گزارش ساعت کاری ثبت نشده است.</Typography>
            ) : (
              <>
                <Stack direction="row" justifyContent="space-between" alignItems="center">
                  <Typography variant="subtitle2">افراد و زمان کار</Typography>
                  <Button size="small" aria-expanded={laborOpen} onClick={() => setLaborOpenFor(laborOpen ? null : id)}>
                    {laborOpen ? "پنهان کردن ساعات کاری" : r.participants_complete ? "دیدن ساعات کاری ثبت‌شده" : "دیدن ساعت کاری من"}
                  </Button>
                </Stack>
                {laborOpen && (
                  <>
                    {!r.participants_complete && <Alert severity="info" sx={{ my: 1 }}>فقط ردیف مربوط به خودتان نمایش داده می‌شود.</Alert>}
                    <Table size="small">
                      <TableHead><TableRow><TableCell>نام</TableCell><TableCell>زمان کار</TableCell></TableRow></TableHead>
                      <TableBody>
                        {r.participants.map((p) => <TableRow key={p.user_id}><TableCell>{p.full_name}{p.is_me ? " (شما)" : ""}</TableCell><TableCell>{formatMinutes(p.minutes)}</TableCell></TableRow>)}
                      </TableBody>
                    </Table>
                  </>
                )}
              </>
            )}
          </>
        )}
      </Paper>
    </>
  );
}
