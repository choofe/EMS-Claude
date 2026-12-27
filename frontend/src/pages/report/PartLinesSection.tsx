import { Alert, Autocomplete, Box, Button, Chip, IconButton, MenuItem, Paper, Stack, TextField, Typography } from "@mui/material";
import DeleteIcon from "@mui/icons-material/DeleteOutline";
import { partsApi, unitsApi } from "../../api/resources";
import type { Part, Unit } from "../../api/types";
import { ErrorAlert } from "../../components/common";
import { foldName } from "../../lib/parts";
import { useLoad } from "../../lib/useLoad";
import { newRowKey, type PartRow } from "./reportForm";

export const emptyPartRow = (isOther: boolean): PartRow => ({ key: newRowKey(), isOther, partId: null, other: "", unitId: null, quantity: "", note: "" });

/** Put a listed part on a row. A quantity typed against another unit is dropped, however the part was picked. */
export const takePart = (r: PartRow, p: Part): Partial<PartRow> => ({
  isOther: false, partId: p.id, other: "", unitId: p.unit_id, ...(r.unitId !== null && r.unitId !== p.unit_id ? { quantity: "" } : {}),
});

/**
 * Part lines of the report. The lists are what the server lets this viewer use for the report's group; it re-checks every
 * line. A listed part brings its unit; if that unit has changed since the line was typed, the quantity is asked again.
 * `reload` is bumped after the server refused a line, so the lists show what changed.
 */
export function PartLinesSection({ title, rows, groupId, reload, maxRows = 30, error, onChange }: {
  title: string; rows: PartRow[]; groupId: number | null; reload: number; maxRows?: number; error?: string;
  onChange: (rows: PartRow[]) => void;
}) {
  const { data, error: loadError } = useLoad(
    () => Promise.all([partsApi.list(false), unitsApi.list(false)]).then(([parts, units]) => ({ parts, units })), [reload]);
  const parts: Part[] = (data?.parts ?? []).filter((p) => p.group_id === null || p.group_id === groupId);
  const units: Unit[] = data?.units ?? [];
  const set = (key: string, patch: Partial<PartRow>) => onChange(rows.map((r) => (r.key === key ? { ...r, ...patch } : r)));

  return (
    <Paper variant="outlined" sx={{ p: 1.5 }} role="group" aria-label={title}>
      <Typography variant="subtitle2" sx={{ mb: 1 }}>{title}</Typography>
      <ErrorAlert error={loadError} />
      <Stack gap={2}>
        {rows.map((r, i) => {
          const part = parts.find((p) => p.id === r.partId) ?? null;
          const unitChanged = !r.isOther && part !== null && r.unitId !== part.unit_id;
          const gone = !!data && groupId !== null && !r.isOther && r.partId !== null && part === null;
          // a listed part may still use a unit that was deactivated: it must stay readable
          const options = part && !units.some((u) => u.id === part.unit_id) ? [...units, { id: part.unit_id, name: part.unit_name }] : units;
          const typed = foldName(r.other);
          const similar = r.isOther && typed.length >= 2
            ? parts.filter((p) => foldName(p.name).includes(typed) || typed.includes(foldName(p.name))).slice(0, 3) : [];
          const n = (i + 1).toLocaleString("fa-IR");
          return (
            <Box key={r.key}>
              <Stack direction={{ xs: "column", sm: "row" }} gap={1} alignItems={{ sm: "flex-start" }}>
                {r.isOther ? (
                  <TextField label={`نام قطعه «سایر» ${n}`} value={r.other} sx={{ flex: 2 }} slotProps={{ htmlInput: { maxLength: 80 } }}
                    onChange={(e) => set(r.key, { other: e.target.value })} />
                ) : (
                  <Autocomplete sx={{ flex: 2 }} options={parts.filter((p) => p.id === r.partId || !rows.some((x) => x.partId === p.id))}
                    value={part} getOptionLabel={(p) => p.name} isOptionEqualToValue={(a, b) => a.id === b.id}
                    onChange={(_, p) => set(r.key, p ? takePart(r, p) : { partId: null })}   // the unit stays: it dates the quantity
                    renderInput={(params) => <TextField {...params} label={`قطعه ${n}`} />} />
                )}
                <TextField label={`مقدار ${n}`} value={r.quantity} sx={{ flex: 1 }} slotProps={{ htmlInput: { inputMode: "decimal", maxLength: 16 } }}
                  onChange={(e) => set(r.key, { quantity: e.target.value })} />
                <TextField select label={`واحد ${n}`} value={options.some((u) => u.id === r.unitId) ? r.unitId : ""} sx={{ flex: 1 }}
                  disabled={!r.isOther} onChange={(e) => set(r.key, { unitId: Number(e.target.value) })}>
                  {options.map((u) => <MenuItem key={u.id} value={u.id}>{u.name}</MenuItem>)}
                </TextField>
                <IconButton aria-label={`حذف ردیف قطعه ${n}`} onClick={() => onChange(rows.filter((x) => x.key !== r.key))}><DeleteIcon /></IconButton>
              </Stack>
              {similar.length > 0 && (
                <Stack direction="row" gap={1} flexWrap="wrap" alignItems="center" sx={{ mt: 0.5 }}>
                  <Typography variant="caption">در فهرست هست؟</Typography>
                  {similar.map((p) => (
                    <Chip key={p.id} size="small" label={p.name} disabled={rows.some((x) => x.partId === p.id)} onClick={() => set(r.key, takePart(r, p))} />
                  ))}
                </Stack>
              )}
              {gone && <Alert severity="warning" sx={{ mt: 0.5 }}>قطعهٔ این ردیف دیگر برای این گروه در دسترس نیست؛ ردیف را عوض یا حذف کنید.</Alert>}
              {unitChanged && (
                <Alert severity="warning" sx={{ mt: 0.5 }} action={<Button color="inherit" size="small" onClick={() => set(r.key, { unitId: part.unit_id, quantity: "" })}>وارد کردن دوبارهٔ مقدار</Button>}>
                  واحد «{part.name}» اکنون «{part.unit_name}» است.
                </Alert>
              )}
              <TextField label={`توضیح ردیف ${n} (اختیاری)`} value={r.note} fullWidth size="small" sx={{ mt: 1 }}
                slotProps={{ htmlInput: { maxLength: 200 } }} onChange={(e) => set(r.key, { note: e.target.value })} />
            </Box>
          );
        })}
        <Stack direction="row" gap={1} flexWrap="wrap">
          <Button variant="outlined" size="small" disabled={rows.length >= maxRows} onClick={() => onChange([...rows, emptyPartRow(false)])}>افزودن از فهرست</Button>
          <Button variant="outlined" size="small" disabled={rows.length >= maxRows} onClick={() => onChange([...rows, emptyPartRow(true)])}>افزودن «سایر»</Button>
        </Stack>
        {error && <Typography variant="body2" color="error">{error}</Typography>}
      </Stack>
    </Paper>
  );
}
