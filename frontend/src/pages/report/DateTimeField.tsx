import { Button, Stack, TextField } from "@mui/material";
import { textsFromDate, tidyTimeText } from "../../lib/jalali";

/** Jalali date + 24h time as two plain text boxes (any digit style accepted). Parsing/validation: lib/jalali.ts. */
export function DateTimeField(p: {
  dateText: string; timeText: string; onChange: (v: { dateText: string; timeText: string }) => void; error?: string;
  labels?: { group: string; date: string; time: string }; hint?: string; dateOnly?: boolean;
}) {
  const labels = p.labels ?? { group: "زمان رویداد", date: "تاریخ رویداد (شمسی)", time: "ساعت رویداد" };
  return (
    <Stack direction={{ xs: "column", sm: "row" }} gap={1.5} alignItems={{ sm: "flex-start" }} role="group" aria-label={labels.group}>
      <TextField label={labels.date} value={p.dateText} placeholder="۱۴۰۵/۰۷/۲۵" error={!!p.error} helperText={p.error ?? p.hint ?? "به شکل سال/ماه/روز"}
        onChange={(e) => p.onChange({ dateText: e.target.value, timeText: p.timeText })} slotProps={{ htmlInput: { dir: "ltr", inputMode: "numeric" } }} sx={{ minWidth: 190 }} />
      {!p.dateOnly && (
        <TextField label={labels.time} value={p.timeText} placeholder="۱۴:۳۰" error={!!p.error}
          onChange={(e) => p.onChange({ dateText: p.dateText, timeText: e.target.value })} slotProps={{ htmlInput: { dir: "ltr", inputMode: "decimal" } }} sx={{ width: 130 }}
          onBlur={() => { const tidy = tidyTimeText(p.timeText); if (tidy !== p.timeText) p.onChange({ dateText: p.dateText, timeText: tidy }); }} />
      )}
      <Button onClick={() => p.onChange(textsFromDate(new Date()))} sx={{ mt: { sm: 1 } }}>اکنون</Button>
    </Stack>
  );
}
