import { useState } from "react";
import { Alert, TextField } from "@mui/material";
import { usersApi } from "../../api/resources";
import type { User } from "../../api/types";
import { FormDialog } from "../../components/common";
import { CODE_REASONS, USERNAME_REASONS, reasonReady } from "../../lib/personnelReasons";
import { ReasonFields } from "./ReasonFields";

export type PersonField = "code" | "mobile" | "username";

const TEXT: Record<PersonField, { title: string; label: string; help: string }> = {
  code: { title: "تغییر کد پرسنلی", label: "کد پرسنلی (۱ تا ۹۹۹۹)", help: "کد پس از ثبت پاک نمی‌شود و فقط می‌تواند عوض شود." },
  mobile: { title: "تغییر شماره موبایل", label: "شماره موبایل", help: "شماره یکتاست و پاک نمی‌شود. تغییر آن بدون دلیل ثبت می‌شود و خود شماره در سابقهٔ ممیزی نمی‌آید." },
  username: { title: "تغییر نام کاربری", label: "نام کاربری (انگلیسی)", help: "حروف انگلیسی، عدد و . _ - ؛ گزارش‌ها و نشست‌های باز این فرد بدون تغییر می‌مانند." },
};

const initialOf = (f: PersonField, u: User): string => (f === "code" ? (u.personnel_code === null ? "" : String(u.personnel_code)) : f === "mobile" ? (u.mobile ?? "") : (u.username ?? ""));

/** Changes ONE identity field of a person: personnel code, mobile or username. A change (not a first value) of the code, and every username change, needs a recorded reason. */
export function FieldDialog({ field, person, onClose, onDone }: { field: PersonField; person: User; onClose: () => void; onDone: () => void }) {
  const initial = initialOf(field, person);
  const [value, setValue] = useState(initial);
  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");
  const needsReason = field === "username" || (field === "code" && person.personnel_code !== null);
  const ready = value.trim() !== "" && value.trim() !== initial && (!needsReason || reasonReady(reason, note));
  const text = TEXT[field];

  return (
    <FormDialog open title={`${text.title} — ${person.full_name}`} submitDisabled={!ready} resetKey={`${value}\u0000${reason}\u0000${note}`} onClose={onClose}
      onSubmit={async () => {
        const v = value.trim();
        const why = needsReason ? { reason, note: note.trim() || undefined } : {};
        if (field === "code") await usersApi.setPersonnelCode(person.id, v, why);
        else if (field === "mobile") await usersApi.setMobile(person.id, v);
        else await usersApi.setUsername(person.id, v, reason, note.trim() || undefined);
        onDone();
      }}>
      {field === "code" && needsReason && (
        <Alert severity="warning">کد پرسنلی کلید تشخیص تکراری در ورود گروهی از Excel است؛ آن را فقط برای اصلاح واقعی تغییر دهید.</Alert>
      )}
      <TextField label={text.label} value={value} onChange={(e) => setValue(e.target.value)} helperText={text.help} slotProps={{ htmlInput: { dir: "ltr", autoCapitalize: "none", "aria-required": true } }} />
      {needsReason && <ReasonFields options={field === "code" ? CODE_REASONS : USERNAME_REASONS} reason={reason} note={note} onReason={setReason} onNote={setNote} />}
    </FormDialog>
  );
}
