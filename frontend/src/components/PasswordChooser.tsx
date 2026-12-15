import { useEffect, useRef, useState } from "react";
import { Alert, Button, FormControl, FormControlLabel, FormLabel, Radio, RadioGroup, Stack, Switch, TextField, Typography } from "@mui/material";
import { DEFAULT_MIN_LENGTH, derivedPassword, generateRandomPassword, mobilePassword, type PasswordMethod } from "../lib/passwordMethods";
import { HelpHint } from "./HelpHint";

interface Props {
  /** the person's mobile and personnel code, as typed or stored: they feed the «mobile» and «derived» methods */
  mobile: string | null | undefined;
  personnelCode: string | number | null | undefined;
  /** the account is MANAGEMENT or AUDITOR: a guessable password then forces the change at the first sign-in */
  privileged: boolean;
  mustChange: boolean;
  onMustChange: (v: boolean) => void;
  /** the password for the form; an empty string means «no method chosen yet» (the caller keeps its save button disabled) */
  onPassword: (password: string) => void;
  /** the active `PASSWORD_MIN_LENGTH` (default 8): the random password is never shorter, the fixed-length methods are disabled below it */
  minLength?: number;
}

const HELP = (
  <>
    <p style={{ marginTop: 0 }}>«تصادفی»: رمزی ۸ تا ۱۰ نویسه‌ای از حروف کوچک و عدد، بدون نویسه‌های شبیه هم؛ قبل از ثبت آن را کپی کنید، پس از بستن پنجره دیگر نمایش داده نمی‌شود.</p>
    <p>«شمارهٔ موبایل»: خود شماره به‌عنوان رمز؛ «مشتق از موبایل و کد»: شماره‌ای که چهار رقم آخرش با کد پرسنلی (چهار رقمی) عوض شده است.</p>
    <p style={{ marginBottom: 0 }}>روش انتخاب‌شده ثبت یا بایگانی نمی‌شود؛ فقط خود رمز در سرور نگه داشته می‌شود (به‌صورت درهم‌شده).</p>
  </>
);

/**
 * One chooser for every place a manager sets a temporary password (new person with an account, account for an existing
 * person, password reset). NO method is preselected; until one is chosen the password stays empty.
 */
export function PasswordChooser({ mobile, personnelCode, privileged, mustChange, onMustChange, onPassword, minLength = DEFAULT_MIN_LENGTH }: Props) {
  const [method, setMethod] = useState<PasswordMethod>("none");
  const [random, setRandom] = useState("");
  const [manual, setManual] = useState("");
  const [copiedFor, setCopiedFor] = useState("");   // the password that was really copied; the label shows only while it is the one on screen
  const [copyFailed, setCopyFailed] = useState(false);
  const shown = useRef<HTMLInputElement>(null);
  const emit = useRef(onPassword);
  emit.current = onPassword;

  const mobileValue = mobilePassword(mobile, minLength);
  const derivedValue = derivedPassword(mobile, personnelCode, minLength);
  const password = method === "random" ? random : method === "mobile" ? mobileValue ?? "" : method === "derived" ? derivedValue ?? "" : method === "manual" ? manual : "";
  const guessable = method === "mobile" || method === "derived";
  const locked = privileged && guessable;

  useEffect(() => { emit.current(password); }, [password]);
  // the minimum may rise after a password was drawn (the settings answer arrives late): a too-short one is never kept
  useEffect(() => { if (method === "random" && random.length < minLength) setRandom(generateRandomPassword(minLength)); }, [method, random, minLength]);
  useEffect(() => { if (locked && !mustChange) onMustChange(true); }, [locked, mustChange, onMustChange]);

  function choose(next: PasswordMethod) {
    setMethod(next);
    setCopyFailed(false);
    if (next === "random") setRandom(generateRandomPassword(minLength));
  }
  /** The clipboard API exists only on HTTPS or localhost (not on a phone that opens the dev server by IP); the fallback selects the visible field and uses the old command. */
  async function copy() {
    const text = random;  // a late answer must not mark a password that has since been replaced
    setCopyFailed(false);
    try {
      if (navigator.clipboard?.writeText) { await navigator.clipboard.writeText(text); setCopiedFor(text); return; }
    } catch { /* fall through to the old command */ }
    const input = shown.current;
    let ok = false;
    if (input) {
      input.focus();
      input.select();
      try { ok = document.execCommand("copy"); } catch { ok = false; }
    }
    if (ok) setCopiedFor(text); else setCopyFailed(true);  // on failure the text stays selected, so a manual copy works
  }

  return (
    <Stack gap={1}>
      <FormControl>
        <FormLabel id="pw-method">رمز موقت <HelpHint label="راهنمای روش‌های رمز موقت">{HELP}</HelpHint></FormLabel>
        <RadioGroup aria-labelledby="pw-method" value={method} onChange={(e) => choose(e.target.value as PasswordMethod)}>
          <FormControlLabel value="random" control={<Radio />} label="تصادفی" />
          <FormControlLabel value="mobile" control={<Radio />} disabled={mobileValue === null} label="شمارهٔ موبایل" />
          <FormControlLabel value="derived" control={<Radio />} disabled={derivedValue === null} label="مشتق از موبایل و کد پرسنلی" />
          <FormControlLabel value="manual" control={<Radio />} label="تایپ دستی" />
        </RadioGroup>
        {method === "none" && <Typography variant="caption" color="text.secondary">یکی از روش‌ها را انتخاب کنید.</Typography>}
        {(mobileValue === null || derivedValue === null) && (
          <Typography variant="caption" color="text.secondary">
            {mobileValue === null ? "روش موبایل بدون شمارهٔ معتبر در دسترس نیست." : "روش مشتق بدون کد پرسنلی معتبر در دسترس نیست."}
          </Typography>
        )}
      </FormControl>
      {method === "random" && (
        <Stack direction="row" gap={1} alignItems="center">
          <TextField label="رمز تولیدشده" value={random} slotProps={{ htmlInput: { readOnly: true, dir: "ltr", ref: shown } }} sx={{ flex: 1 }} />
          <Button onClick={copy}>{copiedFor === random ? "کپی شد" : "کپی"}</Button>
          <Button onClick={() => { setRandom(generateRandomPassword(minLength)); setCopyFailed(false); }}>رمز دیگر</Button>
        </Stack>
      )}
      {method === "random" && copyFailed && <Typography variant="caption" color="error">کپی خودکار در این مرورگر ممکن نیست؛ رمز انتخاب شده است، خودتان کپی کنید.</Typography>}
      {method === "manual" && (
        <TextField label="رمز عبور موقت" type="text" value={manual} onChange={(e) => setManual(e.target.value)} autoComplete="off" slotProps={{ htmlInput: { dir: "ltr" } }} />
      )}
      {guessable && password && <Typography variant="caption" dir="ltr" component="div" sx={{ textAlign: "start" }}>{password}</Typography>}
      <FormControlLabel
        control={<Switch checked={mustChange || locked} disabled={locked} onChange={(e) => onMustChange(e.target.checked)} />}
        label="کاربر در اولین ورود باید رمز را تغییر دهد"
      />
      {locked && <Alert severity="warning">رمز موبایلی یا مشتق از آن قابل حدس است؛ برای حساب مدیر و بازرس تغییر رمز در اولین ورود الزامی است.</Alert>}
    </Stack>
  );
}
