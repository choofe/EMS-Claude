import { useEffect, useState } from "react";
import { Alert, FormControl, FormControlLabel, InputLabel, MenuItem, Select, Stack, Switch, TextField, Typography } from "@mui/material";
import { usersApi } from "../../api/resources";
import type { Group, Role, SameNameCheck } from "../../api/types";
import { toPersianDigits } from "../../lib/dates";
import { FormDialog, Ltr } from "../../components/common";
import { useDebounced } from "../reports/ReportsListPage";
import { PasswordChooser } from "../../components/PasswordChooser";
import { GroupPicker } from "./GroupPicker";

/** The roles a profile may be created with from the panel (MANAGEMENT and AUDITOR are reached by changing the role later). */
export const PROFILE_ROLE_CODES = ["USER", "EXPERT"];

export function RoleChoice({ roles, value, onChange }: { roles: Role[]; value: string; onChange: (v: string) => void }) {
  return (
    <FormControl fullWidth>
      <InputLabel id="profile-role-lbl">نوع حساب</InputLabel>
      <Select labelId="profile-role-lbl" label="نوع حساب" value={value} onChange={(e) => onChange(e.target.value)}>
        {roles.filter((r) => PROFILE_ROLE_CODES.includes(r.code)).map((r) => <MenuItem key={r.code} value={r.code}>{r.label_fa}</MenuItem>)}
      </Select>
    </FormControl>
  );
}

const EMPTY = { first_name: "", last_name: "", personnel_code: "", mobile: "", group_ids: [] as number[], account: false, username: "", role_code: "USER", password: "", must_change: true };

/**
 * Non-blocking notice: people who already have the same name (folded: Arabic letters, spaces, ZWNJ). Name plus code is
 * unique, so a same name never blocks; the notice only helps the manager notice a person typed twice with a wrong code.
 */
function useSameName(first: string, last: string, active: boolean): SameNameCheck | null {
  const f = useDebounced(first.trim(), 400);
  const l = useDebounced(last.trim(), 400);
  // every answer remembers the name it was asked for: it is shown only while the typed name is still that name
  const [found, setFound] = useState<{ first: string; last: string; result: SameNameCheck } | null>(null);
  useEffect(() => {
    if (!active || !f || !l) { setFound(null); return; }
    const ctl = new AbortController();
    usersApi.sameName(f, l, ctl.signal).then((r) => { if (!ctl.signal.aborted) setFound({ first: f, last: l, result: r }); }, () => { if (!ctl.signal.aborted) setFound(null); });
    return () => ctl.abort();
  }, [f, l, active]);
  return active && found && found.first === first.trim() && found.last === last.trim() ? found.result : null;
}

function SameNameNotice({ found }: { found: SameNameCheck }) {
  return (
    <Alert severity="warning">
      <Typography variant="body2">
        {toPersianDigits(String(found.matches_total))} نفر با همین نام از قبل ثبت شده است. اگر یکی از آن‌ها همین شخص است، فرد جدید نسازید؛ کد پرسنلی یا موبایل او را در همان رکورد اصلاح کنید. این هشدار مانع ثبت نیست.
      </Typography>
      <ul style={{ margin: "4px 0 0", paddingInlineStart: 20 }}>
        {found.matches.map((m, i) => (
          <li key={i}>
            <Typography variant="body2" component="span">
              کد {m.personnel_code === null ? "ندارد" : toPersianDigits(String(m.personnel_code))}
              {m.group_codes.length ? `، گروه: ${m.group_codes.join("، ")}` : "، بدون گروه"}
              {m.is_active ? "" : "، غیرفعال"}{m.has_profile ? "، دارای حساب" : ""}
              {m.mobile ? <>، موبایل <Ltr>{m.mobile}</Ltr></> : null}
            </Typography>
          </li>
        ))}
      </ul>
      {found.matches_total > found.matches.length && <Typography variant="caption">و {toPersianDigits(String(found.matches_total - found.matches.length))} نفر دیگر.</Typography>}
    </Alert>
  );
}

/** One form for a new person; the optional switch «ساخت حساب ورود» adds username, type and password (one request, one transaction). */
export function NewPersonDialog({ open, groups, roles, minLength, onClose, onDone }: { open: boolean; groups: Group[]; roles: Role[]; minLength: number; onClose: () => void; onDone: () => void }) {
  const [f, setF] = useState(EMPTY);
  // the form starts clean every time the dialog is opened (the dialog content is unmounted while closed)
  const set = (patch: Partial<typeof EMPTY>) => setF((prev) => ({ ...prev, ...patch }));
  const sameName = useSameName(f.first_name, f.last_name, open);
  const incomplete = !f.first_name.trim() || !f.last_name.trim() || !f.personnel_code.trim() || !f.mobile.trim() || (f.account && (!f.username.trim() || !f.password));

  return (
    <FormDialog open={open} title="فرد جدید" submitLabel="ثبت" submitDisabled={incomplete} onClose={() => { onClose(); setF(EMPTY); }}
      onSubmit={async () => {
        await usersApi.createPerson({
          first_name: f.first_name.trim(), last_name: f.last_name.trim(), personnel_code: f.personnel_code.trim(), mobile: f.mobile.trim(), group_ids: f.group_ids,
          ...(f.account ? { profile: { username: f.username.trim(), password: f.password, role_code: f.role_code, must_change_password: f.must_change } } : {}),
        });
        setF(EMPTY);
        onDone();
      }}>
      <Stack direction={{ xs: "column", sm: "row" }} gap={2}>
        <TextField label="نام" value={f.first_name} onChange={(e) => set({ first_name: e.target.value })} fullWidth />
        <TextField label="نام خانوادگی" value={f.last_name} onChange={(e) => set({ last_name: e.target.value })} fullWidth />
      </Stack>
      {sameName && sameName.matches_total > 0 && <SameNameNotice found={sameName} />}
      <Stack direction={{ xs: "column", sm: "row" }} gap={2}>
        <TextField label="کد پرسنلی" value={f.personnel_code} onChange={(e) => set({ personnel_code: e.target.value })} helperText="عدد ۱ تا ۹۹۹۹" fullWidth slotProps={{ htmlInput: { inputMode: "numeric", dir: "ltr" } }} />
        <TextField label="شماره موبایل" value={f.mobile} onChange={(e) => set({ mobile: e.target.value })} helperText="مثل ۰۹۱۲۱۲۳۴۵۶۷" fullWidth slotProps={{ htmlInput: { inputMode: "tel", dir: "ltr" } }} />
      </Stack>
      <GroupPicker groups={groups} value={f.group_ids} onChange={(v) => set({ group_ids: v })} />
      <FormControlLabel control={<Switch checked={f.account} onChange={(e) => set({ account: e.target.checked, password: "" })} />} label="ساخت حساب ورود" />
      {f.account ? (
        <>
          <TextField label="نام کاربری (انگلیسی)" value={f.username} onChange={(e) => set({ username: e.target.value })} helperText="حروف بزرگ و کوچک یکسان‌اند؛ مثل ali.rezaei" slotProps={{ htmlInput: { dir: "ltr", autoCapitalize: "none" } }} />
          <RoleChoice roles={roles} value={f.role_code} onChange={(v) => set({ role_code: v })} />
          <PasswordChooser mobile={f.mobile} personnelCode={f.personnel_code} privileged={false} mustChange={f.must_change}
            onMustChange={(v) => set({ must_change: v })} onPassword={(p) => set({ password: p })} minLength={minLength} />
        </>
      ) : <Typography variant="caption" color="text.secondary">بدون حساب، فرد فقط می‌تواند در گزارش‌ها نام‌برده شود؛ حساب را بعداً هم می‌توان ساخت.</Typography>}
    </FormDialog>
  );
}
