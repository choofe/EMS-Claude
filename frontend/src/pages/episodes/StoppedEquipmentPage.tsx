import { Alert, Paper, Table, TableBody, TableCell, TableContainer, TableHead, TableRow } from "@mui/material";
import { Link as RouterLink } from "react-router-dom";
import { failureSummaryApi, STOPPED_LIMIT } from "../../api/resources";
import { Empty, ErrorAlert, Loading, Ltr, PageHeader } from "../../components/common";
import { formatJalaliDateTime } from "../../lib/dates";
import { durationText, failureText } from "../../lib/episodes";
import { useLoad } from "../../lib/useLoad";
import { EpisodeChips } from "./EpisodeChips";

/** Equipment that is stopped right now (open failure episodes the viewer may see), oldest stop first. */
export function StoppedEquipmentPage() {
  const { data, error, loading } = useLoad(() => failureSummaryApi.stopped(), []);
  return (
    <>
      <PageHeader title="تجهیزات متوقف" />
      <ErrorAlert error={error} />
      {loading && !data ? <Loading /> : data && data.length === 0 && !error ? <Empty text="توقف فعالی برای نمایش به شما وجود ندارد." /> : data && (
        <TableContainer component={Paper} variant="outlined">
          <Table size="small">
            <TableHead><TableRow><TableCell>تجهیز</TableCell><TableCell>گروه</TableCell><TableCell>متوقف از</TableCell><TableCell>مدت خرابی</TableCell><TableCell>توقف در ساعت کاری</TableCell><TableCell>عامل</TableCell><TableCell>جزئیات</TableCell></TableRow></TableHead>
            <TableBody>
              {data.map((s) => (
                <TableRow key={s.id} hover>
                  <TableCell><Ltr>{s.equipment.code}</Ltr></TableCell>
                  <TableCell>{s.group.name}</TableCell>
                  <TableCell>{formatJalaliDateTime(s.started_at)}</TableCell>
                  <TableCell>{failureText(s)}</TableCell>
                  <TableCell>تا اکنون {durationText(s.downtime_so_far_minutes, s.operating_day_minutes)}</TableCell>
                  <TableCell><EpisodeChips chips={s.causes} /></TableCell>
                  <TableCell><RouterLink to={`/episodes/${s.id}`}>مشاهده</RouterLink></TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          {data.length >= STOPPED_LIMIT && <Alert severity="warning" sx={{ m: 1 }}>فقط قدیمی‌ترین {STOPPED_LIMIT} توقف نمایش داده می‌شود؛ توقف‌های جدیدتر در این فهرست نیست.</Alert>}
          {data.some((s) => s.start_entered_at_restore) && <Alert severity="info" sx={{ m: 1 }}>ساعت شروع برخی توقف‌ها هنگام رفع ثبت شده است.</Alert>}
        </TableContainer>
      )}
    </>
  );
}
