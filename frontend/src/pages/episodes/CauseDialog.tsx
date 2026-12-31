import { useState } from "react";
import { Button, Dialog, DialogActions, DialogContent, DialogTitle } from "@mui/material";
import { failureSummaryApi, reportsApi } from "../../api/resources";
import type { EpisodeSummary } from "../../api/types";
import { ErrorAlert, Loading } from "../../components/common";
import { useLoad } from "../../lib/useLoad";
import { toTag, type Chip } from "../report/reportForm";
import { chipsOf, TagPicker, withCurrent } from "../report/TagPicker";

/** Change the causes of one stop. `onDone` reloads the page: after a save, and after the server refused a stale view. */
export function CauseDialog({ episode, onClose, onDone }: { episode: EpisodeSummary; onClose: () => void; onDone: () => void }) {
  const [seen] = useState(() => chipsOf(episode.causes)); // what the author saw when opening
  const [value, setValue] = useState<Chip[]>(seen);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const list = useLoad(() => reportsApi.failureTypes(episode.group.id), [episode.group.id]);
  const unchanged = JSON.stringify(value) === JSON.stringify(seen);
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
        {list.loading ? <Loading /> : <TagPicker label="عامل خرابی" mainLabel="عامل اصلی" items={withCurrent(list.data ?? undefined, episode.causes)} value={value} onChange={setValue} />}
      </DialogContent>
      <DialogActions>
        {error ? <Button onClick={onDone}>دریافت دوباره</Button> : null}
        <Button onClick={onClose} disabled={busy}>انصراف</Button>
        <Button variant="contained" onClick={save} disabled={busy || unchanged || value.length === 0}>ذخیره</Button>
      </DialogActions>
    </Dialog>
  );
}
