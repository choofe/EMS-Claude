import { useState } from "react";
import { Button, Chip as MuiChip, Stack, TextField, Typography } from "@mui/material";
import type { EpisodeChip, TagItem } from "../../api/types";
import { toPersianDigits } from "../../lib/dates";
import { MAX_CHIPS, MAX_CHIP_TEXT, type Chip } from "./reportForm";

/** The chips a stop already has, as form values. */
export const chipsOf = (chips: EpisodeChip[]): Chip[] => chips.map((c) => (c.item_id === null ? { itemId: null, text: c.text ?? "" } : { itemId: c.item_id, text: "" }));

/** The list plus the items already on the stop: a deactivated one stays usable there, with its name. */
export function withCurrent(items: TagItem[] | undefined, current: EpisodeChip[]): TagItem[] | undefined {
  if (!items) return items;
  const gone = current.flatMap((c) => (c.item_id === null || items.some((i) => i.id === c.item_id) ? [] : [{ id: c.item_id, group_id: null, name: c.name ?? "", is_active: false }]));
  return [...items, ...gone];
}

/** Up to three causes or restore actions, from the managed list or as short free text. The FIRST one is the main one. */
export function TagPicker(p: { label: string; mainLabel: string; items: TagItem[] | undefined; value: Chip[]; onChange: (v: Chip[]) => void; error?: string }) {
  const [other, setOther] = useState("");
  const full = p.value.length >= MAX_CHIPS;
  const nameOf = (c: Chip) => (c.itemId === null ? c.text : p.items ? p.items.find((i) => i.id === c.itemId)?.name ?? "مورد نامعتبر" : "مورد انتخاب‌شده");
  const free = (p.items ?? []).filter((i) => !p.value.some((c) => c.itemId === i.id));
  const text = other.trim();
  const addOther = () => {
    if (!text || full || p.value.some((c) => c.itemId === null && c.text === text)) return;
    p.onChange([...p.value, { itemId: null, text }]);
    setOther("");
  };
  return (
    <Stack gap={1} role="group" aria-label={p.label}>
      <Typography variant="subtitle2">{p.label}</Typography>
      {p.value.length > 0 && (
        <>
          <Stack direction="row" flexWrap="wrap" gap={1}>
            {p.value.map((c, n) => (
              <MuiChip key={c.itemId ?? `t-${c.text}`} color={n === 0 ? "primary" : "default"} variant={n === 0 ? "filled" : "outlined"}
                label={n === 0 ? `${p.mainLabel}: ${nameOf(c)}` : nameOf(c)}
                onClick={n === 0 ? undefined : () => p.onChange([c, ...p.value.filter((x) => x !== c)])}
                onDelete={() => p.onChange(p.value.filter((x) => x !== c))} />
            ))}
          </Stack>
          {p.value.length > 1 && <Typography variant="caption" color="text.secondary">فقط «{p.mainLabel}» در آمار اصلی شمرده می‌شود؛ برای تغییر آن روی مورد درست بزنید.</Typography>}
        </>
      )}
      {!full && (
        <>
          <Stack direction="row" flexWrap="wrap" gap={1}>
            {free.map((i) => <MuiChip key={i.id} variant="outlined" label={`+ ${i.name}`} onClick={() => p.onChange([...p.value, { itemId: i.id, text: "" }])} />)}
          </Stack>
          <Stack direction="row" gap={1}>
            <TextField size="small" label={`سایر ${p.label}`} value={other} onChange={(e) => setOther(e.target.value)} slotProps={{ htmlInput: { maxLength: MAX_CHIP_TEXT } }}
              onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); addOther(); } }} />
            <Button onClick={addOther} disabled={!text}>افزودن</Button>
          </Stack>
        </>
      )}
      <Typography variant="caption" color={p.error ? "error" : "text.secondary"}>{p.error ?? `حداکثر ${toPersianDigits(String(MAX_CHIPS))} مورد`}</Typography>
    </Stack>
  );
}
