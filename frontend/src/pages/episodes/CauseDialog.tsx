import { useState } from "react";
import { Button, Dialog, DialogActions, DialogContent, DialogTitle } from "@mui/material";
import { ApiError } from "../../api/http";
import { failureSummaryApi, reportsApi } from "../../api/resources";
import type { EpisodeSummary } from "../../api/types";
import { ErrorAlert, Loading } from "../../components/common";
import { useLoad } from "../../lib/useLoad";
import { sameChips, toTag, type Chip } from "../report/reportForm";
import { causeOptions, chipsOf, TagPicker } from "../report/TagPicker";

/** The stop is no longer what the dialog shows (causes changed, closed, or out of reach): saving again cannot work. */
const isOutdated = (e: unknown) => e instanceof ApiError && (e.code === "failure_causes_changed" || e.status === 403 || e.status === 404);

/** Change the causes of one stop. `onDone` reloads the page: after a save, and after the server refused a stale view.
 * Other failures (network, validation) keep the dialog and the choice for another try. */
export function CauseDialog({ episode, onClose, onDone }: { episode: EpisodeSummary; onClose: () => void; onDone: () => void }) {
  const [seen] = useState(() => chipsOf(episode.causes)); // what the author saw when opening
  const [value, setValue] = useState<Chip[]>(seen);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const list = useLoad(() => reportsApi.failureTypes(episode.group.id), [episode.group.id]);
  const outdated = isOutdated(error);
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await failureSummaryApi.changeCauses(episode.id, value.map(toTag), seen.map(toTag));
      onDone();
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  };
  return (
    <Dialog open onClose={busy ? undefined : onClose} fullWidth maxWidth="sm" aria-labelledby="cause-title">
      <DialogTitle id="cause-title">تغییر عامل خرابی</DialogTitle>
      <DialogContent dividers>
        <ErrorAlert error={error ?? list.error} />
        {list.loading ? <Loading /> : <TagPicker label="عامل خرابی" mainLabel="عامل اصلی" items={causeOptions(list.data ?? undefined, episode.cause_group_id, episode.causes)} value={value} onChange={setValue} disabled={busy} />}
      </DialogContent>
      <DialogActions>
        {outdated && <Button onClick={onDone}>دریافت دوباره</Button>}
        <Button onClick={onClose} disabled={busy}>انصراف</Button>
        <Button variant="contained" onClick={save} disabled={busy || outdated || sameChips(value, seen) || value.length === 0}>ذخیره</Button>
      </DialogActions>
    </Dialog>
  );
}
