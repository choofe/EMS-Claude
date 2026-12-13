import { FormControl, InputLabel, MenuItem, Select, TextField } from "@mui/material";
import type { ReasonOption } from "../../lib/personnelReasons";

/** The mandatory reason (and note) of a code or username change. */
export function ReasonFields({ options, reason, note, onReason, onNote }: {
  options: ReasonOption[]; reason: string; note: string; onReason: (v: string) => void; onNote: (v: string) => void;
}) {
  return (
    <>
      <FormControl fullWidth>
        <InputLabel id="change-reason-lbl">دلیل تغییر</InputLabel>
        <Select labelId="change-reason-lbl" label="دلیل تغییر" value={reason} onChange={(e) => onReason(e.target.value)} SelectDisplayProps={{ "aria-required": true }}>
          {options.map((o) => <MenuItem key={o.value} value={o.value}>{o.label}</MenuItem>)}
        </Select>
      </FormControl>
      <TextField label={reason === "OTHER" ? "توضیح (الزامی)" : "توضیح (اختیاری)"} value={note} onChange={(e) => onNote(e.target.value)} slotProps={{ htmlInput: { maxLength: 200, "aria-required": reason === "OTHER" } }} />
    </>
  );
}
