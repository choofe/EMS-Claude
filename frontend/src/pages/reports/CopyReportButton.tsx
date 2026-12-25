import { useRef, useState } from "react";
import { Alert, Button, Checkbox, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, TextField } from "@mui/material";
import CopyIcon from "@mui/icons-material/ContentCopy";
import type { ReportDetail } from "../../api/types";
import { copyText } from "../../lib/clipboard";
import { reportText } from "./reportText";

/** Preview first, so the reader sees exactly what leaves the system. People and hours are off each time it opens. */
export function CopyReportButton({ report }: { report: ReportDetail }) {
  const [open, setOpen] = useState(false);
  const [people, setPeople] = useState(false);
  const [result, setResult] = useState<boolean | null>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  const text = reportText(report, people);
  const others = report.participants.some((p) => !p.is_me);
  return (
    <>
      <Button variant="outlined" size="small" startIcon={<CopyIcon />} onClick={() => { setPeople(false); setResult(null); setOpen(true); }}>کپی متن</Button>
      <Dialog open={open} onClose={() => setOpen(false)} fullWidth maxWidth="sm" aria-labelledby="copy-report-title">
        <DialogTitle id="copy-report-title">کپی متن گزارش</DialogTitle>
        <DialogContent>
          {report.participants.length > 0 && (
            <FormControlLabel control={<Checkbox checked={people} onChange={(e) => { setPeople(e.target.checked); setResult(null); }} />}
              label={report.participants_complete ? "نام افراد و ساعت کار هم باشد" : "ساعت کار من هم باشد"} />
          )}
          {people && others && <Alert severity="warning" sx={{ mb: 1 }}>نام و ساعت همکاران هم در متن است و هر جا بفرستید دیده می‌شود.</Alert>}
          <TextField multiline fullWidth minRows={6} value={text} inputRef={field} slotProps={{ htmlInput: { readOnly: true, "aria-label": "متن گزارش" } }} />
          {result !== null && (
            <Alert severity={result ? "success" : "info"} sx={{ mt: 1 }}>{result ? "کپی شد." : "کپی خودکار انجام نشد؛ متن انتخاب شده را دستی کپی کنید."}</Alert>
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setOpen(false)}>بستن</Button>
          <Button variant="contained" onClick={() => void copyText(text, field.current).then(setResult)}>کپی</Button>
        </DialogActions>
      </Dialog>
    </>
  );
}
