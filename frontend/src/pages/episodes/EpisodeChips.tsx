import { Chip, Stack } from "@mui/material";
import type { EpisodeChip } from "../../api/types";
import { chipLabel } from "../../lib/episodes";

/** The first chip is the MAIN one: shown filled, the others outlined. */
export function EpisodeChips({ chips }: { chips: EpisodeChip[] }) {
  if (chips.length === 0) return <>—</>;
  return (
    <Stack direction="row" gap={0.5} flexWrap="wrap" component="span">
      {chips.map((c, i) => <Chip key={i} size="small" color={i === 0 ? "primary" : "default"} variant={i === 0 ? "filled" : "outlined"} label={chipLabel(c)} title={i === 0 ? "عامل اصلی" : undefined} />)}
    </Stack>
  );
}
