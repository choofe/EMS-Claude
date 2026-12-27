import { Typography } from "@mui/material";
import type { ReportDetail } from "../../api/types";
import { lineText, partLinesLabel } from "../../lib/parts";

/** The part lines of a report, as every viewer of the report may read them. Nothing when there are none. */
export function PartLinesList({ report }: { report: ReportDetail }) {
  if (!report.part_lines?.length) return null;
  return (
    <>
      <Typography variant="subtitle2" sx={{ mt: 2 }}>{partLinesLabel(report.report_type.kind)}</Typography>
      <ul style={{ margin: 0 }}>
        {report.part_lines.map((l, i) => (
          <Typography component="li" key={i}>{lineText(l)}{l.note ? ` — ${l.note}` : ""}</Typography>
        ))}
      </ul>
    </>
  );
}
