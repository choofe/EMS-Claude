import { Chip } from "@mui/material";
import type { ReportListItem } from "../../api/types";

/** One theme colour per built-in kind; manager-made types stay neutral. The name is always shown, never colour alone. */
const COLORS = { FAILURE: "error", MONITORING: "success", MATERIAL_REQUEST: "warning", TOPIC: "secondary" } as const;

export const TypeChip = ({ type }: { type: ReportListItem["report_type"] }) => (
  <Chip size="small" variant="outlined" color={COLORS[type.kind as keyof typeof COLORS] ?? "default"} label={type.name_fa} />
);
