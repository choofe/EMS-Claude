import { useState } from "react";
import { Alert, FormControl, InputLabel, MenuItem, Select, Typography } from "@mui/material";
import { usersApi } from "../../api/resources";
import type { Role, User } from "../../api/types";
import { FormDialog } from "../../components/common";
import { PRIVILEGED_ROLES } from "../../lib/passwordMethods";

/** Changes the role of an account (the only way to a manager or auditor account). It applies at once and is audited with the old and new role. */
export function RoleChangeDialog({ person, roles, onClose, onDone }: { person: User; roles: Role[]; onClose: () => void; onDone: () => void }) {
  const [role, setRole] = useState(person.role_code ?? "");
  const label = (code: string) => roles.find((r) => r.code === code)?.label_fa ?? code;
  const changed = role !== "" && role !== person.role_code;
  return (
    <FormDialog open title={`تغییر نقش — ${person.full_name}`} submitLabel="تغییر نقش" danger={changed && PRIVILEGED_ROLES.includes(role)} submitDisabled={!changed} resetKey={role} onClose={onClose}
      onSubmit={async () => { await usersApi.update(person.id, { role_code: role }); onDone(); }}>
      <Typography>نقش فعلی: {person.role_label_fa}</Typography>
      <FormControl fullWidth>
        <InputLabel id="role-change-lbl">نقش جدید</InputLabel>
        <Select labelId="role-change-lbl" label="نقش جدید" value={role} onChange={(e) => setRole(e.target.value)} SelectDisplayProps={{ "aria-required": true }}>
          {roles.map((r) => <MenuItem key={r.code} value={r.code}>{r.label_fa}</MenuItem>)}
        </Select>
      </FormControl>
      {changed && <Typography variant="body2">نقش «{person.role_label_fa}» به «{label(role)}» تغییر می‌کند و همین حالا اعمال می‌شود.</Typography>}
      {changed && PRIVILEGED_ROLES.includes(role) && (
        <Alert severity="warning">این نقش به همهٔ گروه‌ها دسترسی دارد. بهتر است تغییر رمز در اولین ورود فعال شود («اجبار تغییر رمز» در منوی همین فرد).</Alert>
      )}
    </FormDialog>
  );
}
