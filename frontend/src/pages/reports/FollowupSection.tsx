import { useEffect, useRef, useState } from "react";
import { Button, Divider, Stack, Typography } from "@mui/material";
import { reportsApi } from "../../api/resources";
import type { ReportDetail } from "../../api/types";
import { ErrorAlert } from "../../components/common";
import { formatJalaliDateTime } from "../../lib/dates";
import { FollowupChip } from "./FollowupChip";

/** Follow-up state of one report; the button appears only when the server says the viewer may mark it. */
export function FollowupSection({ report, onChange }: { report: ReportDetail; onChange: (r: ReportDetail) => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  // an answer that arrives after the reader moved to another report must not replace what that page shows
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  const f = report.followup;
  if (!f) return null;

  async function set(done: boolean) {
    setBusy(true); setError(null);
    try { const next = await reportsApi.setFollowup(report.id, done); if (alive.current) onChange(next); }
    catch (e) { setError(e); }
    finally { setBusy(false); }
  }

  return (
    <>
      <Divider sx={{ my: 1.5 }} />
      <Stack direction="row" gap={1.5} alignItems="center" flexWrap="wrap">
        <FollowupChip followup={f} />
        {f.done && f.done_by && <Typography variant="body2">دیده و اقدام شد: {f.done_by.full_name}، {formatJalaliDateTime(f.done_at)}</Typography>}
        {report.can_mark_followup && (
          <Button size="small" variant={f.done ? "text" : "contained"} disabled={busy} onClick={() => void set(!f.done)}>
            {f.done ? "برداشتن علامت" : "دیده و اقدام شد"}
          </Button>
        )}
      </Stack>
      <ErrorAlert error={error} />
    </>
  );
}
