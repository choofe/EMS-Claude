import { Chip } from "@mui/material";
import DoneIcon from "@mui/icons-material/CheckCircleOutline";
import PendingIcon from "@mui/icons-material/PendingActionsOutlined";
import type { Followup } from "../../api/types";

/** State by text and icon, not by colour alone. Nothing for a report that asks for no follow-up. */
export function FollowupChip({ followup }: { followup?: Followup | null }) {
  if (!followup) return null;
  return followup.done
    ? <Chip size="small" color="success" variant="outlined" icon={<DoneIcon />} label="پیگیری شد" />
    : <Chip size="small" color="warning" icon={<PendingIcon />} label="در انتظار پیگیری" />;
}
