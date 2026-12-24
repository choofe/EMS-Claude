import { useState } from "react";
import { ClickAwayListener, IconButton, Tooltip } from "@mui/material";
import WarningIcon from "@mui/icons-material/WarningAmber";
import { Ltr } from "../../components/common";

/** Warning icon beside a report number; the text opens on hover, keyboard focus or click (touch screens have no hover). */
export function OverlapMark({ others }: { others: { id: number; report_number: string }[] }) {
  const [open, setOpen] = useState(false);
  return (
    <ClickAwayListener onClickAway={() => setOpen(false)}>
      <span>
        <Tooltip describeChild arrow slotProps={{ tooltip: { sx: { fontSize: "1rem", lineHeight: 1.8, p: 1.5, maxWidth: 360 } } }} open={open} onOpen={() => setOpen(true)} onClose={() => setOpen(false)} disableTouchListener
          title={<>برای بررسی: زمان این گزارش با گزارش {others.map((o, i) => <span key={o.id}>{i > 0 ? "، " : ""}<Ltr>{o.report_number}</Ltr></span>)} هم‌پوشانی دارد.</>}>
          <IconButton size="small" color="warning" aria-label="اخطار هم‌پوشانی زمان" onClick={() => setOpen(true)}>
            <WarningIcon fontSize="small" />
          </IconButton>
        </Tooltip>
      </span>
    </ClickAwayListener>
  );
}
