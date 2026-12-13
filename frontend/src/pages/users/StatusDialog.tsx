import { useEffect, useState } from "react";
import { Button, Dialog, DialogActions, DialogContent, DialogTitle, FormControlLabel, Stack, Switch, Typography } from "@mui/material";
import { usersApi } from "../../api/resources";
import type { User } from "../../api/types";
import { ErrorAlert } from "../../components/common";
import { HelpHint } from "../../components/HelpHint";

const PERSON_HELP = "فرد غیرفعال نه وارد می‌شود و نه در فهرست‌های انتخاب نام می‌آید، ولی گزارش‌های گذشتهٔ او می‌ماند. غیرفعال‌کردن نشست‌های او را فوراً می‌بندد.";
const LOGIN_HELP = "با خاموش‌کردن ورود، فرد فعال می‌ماند و می‌تواند در گزارش‌ها نام‌برده شود، ولی نمی‌تواند وارد سامانه شود و نشست‌های او بسته می‌شود.";

/** The two separate switches of a person: «وضعیت فرد» (active) and «ورود به سامانه» (sign-in, only for an ACTIVE person with an account). Each switch acts at once. */
export function StatusDialog({ person, onClose, onChanged }: { person: User | null; onClose: () => void; onChanged: () => void }) {
  const [cur, setCur] = useState<User | null>(person);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  useEffect(() => { setCur(person); setError(null); }, [person]);

  async function run(action: (u: User) => Promise<User>) {
    if (!cur) return;
    setBusy(true);
    setError(null);
    try { setCur(await action(cur)); onChanged(); } catch (e) { setError(e); } finally { setBusy(false); }
  }

  return (
    <Dialog open={!!person && !!cur} onClose={busy ? undefined : onClose} fullWidth maxWidth="sm">
      <DialogTitle>{`وضعیت و ورود — ${cur?.full_name ?? ""}`}</DialogTitle>
      <DialogContent>
        {cur && (
          <Stack gap={1} sx={{ pt: 1 }}>
            <Stack direction="row" alignItems="center">
              <FormControlLabel disabled={busy} label={`وضعیت فرد: ${cur.is_active ? "فعال" : "غیرفعال"}`}
                control={<Switch checked={cur.is_active} onChange={() => run((u) => usersApi.setActive(u.id, !u.is_active))} />} />
              <HelpHint label="راهنمای وضعیت فرد">{PERSON_HELP}</HelpHint>
            </Stack>
            {cur.has_login && (
              <Stack direction="row" alignItems="center">
                {cur.is_active ? (
                  <FormControlLabel disabled={busy} label={`ورود به سامانه: ${cur.login_enabled ? "روشن" : "خاموش"}`}
                    control={<Switch checked={cur.login_enabled} onChange={() => run((u) => usersApi.setLogin(u.id, !u.login_enabled))} />} />
                ) : <Typography>ورود به سامانه: فرد غیرفعال است، ورود ندارد.</Typography>}
                <HelpHint label="راهنمای ورود به سامانه">{LOGIN_HELP}</HelpHint>
              </Stack>
            )}
            <ErrorAlert error={error} />
          </Stack>
        )}
      </DialogContent>
      <DialogActions sx={{ px: 3, pb: 2 }}><Button onClick={onClose} disabled={busy}>بستن</Button></DialogActions>
    </Dialog>
  );
}
