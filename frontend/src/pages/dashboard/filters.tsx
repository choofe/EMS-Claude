import type { ReactNode } from "react";
import { Alert, Stack, TextField } from "@mui/material";
import { apiDay } from "../../lib/kpi";

export interface Days { from: string; to: string }

/** The two Jalali date boxes. `range` is null while a date is unreadable or the range is reversed: nothing is sent. */
export function useDays(days: Days, onChange: (d: Days) => void) {
  const from = apiDay(days.from);
  const to = apiDay(days.to);
  const reversed = from !== null && to !== null && from > to;
  const field = (key: keyof Days, label: string, bad: boolean): ReactNode => (
    <TextField size="small" label={label} value={days[key]} error={bad} helperText={bad ? "تاریخ شمسی معتبر نیست (مثل ۱۴۰۵/۰۷/۲۵)" : undefined}
      onChange={(e) => onChange({ ...days, [key]: e.target.value })} slotProps={{ htmlInput: { dir: "ltr", inputMode: "numeric" } }} />
  );
  return {
    range: from && to && !reversed ? { date_from: from, date_to: to } : null,
    fields: <>{field("from", "از تاریخ (شمسی)", from === null)}{field("to", "تا تاریخ (شمسی)", to === null)}</>,
    warning: reversed ? <Alert severity="error">تاریخ شروع بعد از تاریخ پایان است.</Alert> : null,
  };
}

export const FilterRow = ({ children }: { children: ReactNode }) => <Stack direction={{ xs: "column", sm: "row" }} gap={1.5}>{children}</Stack>;
