import { FormControl, FormControlLabel, FormHelperText, FormLabel, Radio, RadioGroup, Stack, TextField, Typography } from "@mui/material";
import { formatJalaliDateTime } from "../../lib/dates";
import { tidyTimeText } from "../../lib/jalali";
import { earlierStopStart, stopOf, type FormState, type StopStart } from "./reportForm";

/** Asked only of a report that opens a stop with work (redesign-stop-time). The author decides: nothing is preselected. */
export function StopStartField({ form, error, onChange }: { form: FormState; error?: string; onChange: (v: StopStart) => void }) {
  const stop = stopOf(form);
  const set = (p: Partial<StopStart>) => onChange({ ...stop, ...p });
  const result = earlierStopStart(form);
  const box = (label: string, key: "hours" | "minutes" | "dateText" | "timeText", placeholder: string, width: number) => (
    <TextField label={label} value={stop[key]} placeholder={placeholder} error={!!error} sx={{ width }}
      onChange={(e) => set({ [key]: e.target.value })} slotProps={{ htmlInput: { dir: "ltr", inputMode: key === "timeText" ? "decimal" : "numeric" } }}
      onBlur={key === "timeText" ? () => { const tidy = tidyTimeText(stop.timeText); if (tidy !== stop.timeText) set({ timeText: tidy }); } : undefined} />
  );
  return (
    <Stack gap={1.5}>
      <FormControl error={!!error}>
        <FormLabel id="stop-timing">توقف تجهیز از چه زمانی شروع شده است؟</FormLabel>
        <RadioGroup aria-labelledby="stop-timing" value={stop.timing} onChange={(e) => set({ timing: e.target.value as StopStart["timing"] })}>
          <FormControlLabel value="SAME" control={<Radio />} label="هم‌زمان با شروع این کار" />
          <FormControlLabel value="EARLIER" control={<Radio />} label="پیش از شروع این کار" />
        </RadioGroup>
        {error && <FormHelperText>{error}</FormHelperText>}
      </FormControl>
      {stop.timing === "EARLIER" && (
        <>
          <RadioGroup row aria-label="شیوهٔ وارد کردن شروع توقف" value={stop.entry} onChange={(e) => set({ entry: e.target.value as StopStart["entry"] })}>
            <FormControlLabel value="BEFORE" control={<Radio />} label="چقدر قبل‌تر" />
            <FormControlLabel value="AT" control={<Radio />} label="تاریخ و ساعت" />
          </RadioGroup>
          <Stack direction="row" gap={1.5} flexWrap="wrap">
            {stop.entry === "BEFORE" ? (
              <>{box("ساعت قبل‌تر", "hours", "۲", 130)}{box("دقیقه قبل‌تر", "minutes", "۳۰", 130)}</>
            ) : (
              <>{box("تاریخ شروع توقف", "dateText", "خالی = روز کار", 190)}{box("ساعت شروع توقف", "timeText", "۱۴:۳۰", 150)}</>
            )}
          </Stack>
          {result && <Typography variant="body2" color="text.secondary">شروع توقف: {formatJalaliDateTime(result)}</Typography>}
        </>
      )}
    </Stack>
  );
}
