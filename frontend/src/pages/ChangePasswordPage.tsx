import { useState, type FormEvent } from "react";
import { Alert, Box, Button, Card, CardContent, Stack, Typography } from "@mui/material";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../auth/AuthProvider";
import { ErrorAlert } from "../components/common";
import { PasswordField } from "../components/PasswordField";
import { ApiError } from "../api/http";
import { passwordProblemMessage } from "../i18n/messages";
import { needsStrictPassword, strictPasswordProblems } from "../lib/strictPassword";

export function ChangePasswordPage() {
  const { user, changePassword, logout } = useAuth();
  const navigate = useNavigate();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const forced = !!user?.must_change_password;
  const mismatch = again !== "" && next !== again;
  const strict = needsStrictPassword(user?.role_code);
  const problems = strict && next !== "" ? strictPasswordProblems(next) : [];

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await changePassword(current, next);
      navigate("/", { replace: true });
    } catch (err) {
      setError(err);
      setBusy(false);
    }
  }

  return (
    <Box sx={{ minHeight: "100vh", display: "grid", placeItems: "center", p: 2, bgcolor: "grey.100" }}>
      <Card sx={{ width: "100%", maxWidth: 420 }}>
        <CardContent>
          <form onSubmit={submit} noValidate>
            <Stack gap={2}>
              <Typography variant="h5" component="h1" textAlign="center">تغییر رمز عبور</Typography>
              {forced && <Alert severity="warning">برای ادامه باید رمز عبور خود را تغییر دهید.</Alert>}
              <PasswordField label="رمز عبور فعلی" value={current} onChange={(e) => setCurrent(e.target.value)} autoComplete="current-password" slotProps={{ htmlInput: { dir: "ltr" } }} />
              {strict && (
                <Alert severity="info">
                  رمز عبور مدیران و بازرسان باید حداقل ۱۰ نویسه باشد و یک حرف بزرگ و یک حرف کوچک انگلیسی، یک رقم و یک نماد (مثل ! یا #) داشته باشد.
                </Alert>
              )}
              <PasswordField label="رمز عبور جدید" value={next} onChange={(e) => setNext(e.target.value)} autoComplete="new-password"
                error={problems.length > 0} helperText={problems.length > 0 ? problems.map(passwordProblemMessage).join(" ") : undefined}
                slotProps={{ htmlInput: { dir: "ltr" } }} />
              <PasswordField label="تکرار رمز عبور جدید" value={again} onChange={(e) => setAgain(e.target.value)} autoComplete="new-password"
                error={mismatch} helperText={mismatch ? "تکرار رمز با رمز جدید یکسان نیست." : undefined} slotProps={{ htmlInput: { dir: "ltr" } }} />
              {error instanceof ApiError && error.status === 401 && error.code === "invalid_credentials"
                ? <Alert severity="error">رمز عبور فعلی نادرست است. صفحه‌کلید را روی انگلیسی بگذارید و با دکمهٔ چشم رمز را بررسی کنید.</Alert>
                : <ErrorAlert error={error} />}
              <Button type="submit" variant="contained" size="large" disabled={busy || !current || !next || next !== again || problems.length > 0}>ذخیره رمز جدید</Button>
              {forced ? (
                <Button onClick={async () => { await logout(); navigate("/login"); }}>خروج</Button>
              ) : (
                <Button onClick={() => navigate(-1)}>بازگشت</Button>
              )}
            </Stack>
          </form>
        </CardContent>
      </Card>
    </Box>
  );
}
