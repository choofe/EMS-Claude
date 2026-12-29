import { Box, Divider, Stack, Typography } from "@mui/material";
import { Link as RouterLink } from "react-router-dom";
import type { ReportDetail } from "../../api/types";
import { Ltr } from "../../components/common";
import { formatEventTime } from "../../lib/dates";
import { lineText } from "../../lib/parts";

const NumberLink = ({ id, number }: { id: number; number: string }) => <Box component={RouterLink} to={`/reports/${id}`}><Ltr>{number}</Ltr></Box>;

/** Both directions of the request link, as far as the server shows them to this viewer. */
export function LinkedReports({ report }: { report: ReportDetail }) {
  const requests = report.requests ?? [];
  if (!report.source && !requests.length) return null;
  return (
    <>
      <Divider sx={{ my: 1.5 }} />
      {report.source && <Typography>درخواست برای گزارش <NumberLink id={report.source.id} number={report.source.report_number} /></Typography>}
      {requests.length > 0 && (
        <Stack gap={0.5}>
          <Typography variant="subtitle2">درخواست‌های قطعهٔ این گزارش</Typography>
          {requests.map((q) => (
            <Box key={q.id}>
              <Typography variant="body2">
                <NumberLink id={q.id} number={q.report_number} /> · {q.creator.full_name} · {formatEventTime(q.event_datetime, true)}{q.followup_done ? " · پیگیری شد" : ""}
              </Typography>
              <Typography variant="body2" color="text.secondary">{q.part_lines.map(lineText).join("، ")}</Typography>
            </Box>
          ))}
        </Stack>
      )}
    </>
  );
}
