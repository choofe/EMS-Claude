import { useState } from "react";
import { Alert, Button, Dialog, DialogActions, DialogContent, DialogTitle, Typography } from "@mui/material";

/** A date-only monitoring report on a stopped equipment is filed only knowingly; «بازگشت» is the default. */
export function StoppedMonitoringDialog({ onBack, onContinue }: { onBack: () => void; onContinue: () => void }) {
  const [more, setMore] = useState(false);
  return (
    <Dialog open onClose={onBack} maxWidth="xs" fullWidth>
      <DialogTitle>تجهیز متوقف است</DialogTitle>
      <DialogContent>
        <Alert severity="error">این گزارش پایش روی تجهیز متوقف ثبت می‌شود. فقط اگر از رفع خرابی پیش از پایش مطمئنید، یا پایش شما کار تعمیراتی نیست، ادامه دهید.</Alert>
        <Typography variant="body2" sx={{ my: 1 }}>ساعت کار این پایش در ساعت کاری توقف حساب نمی‌شود، ولی در ساعت پایش ثبت می‌شود.</Typography>
        {more && (
          <Typography variant="body2" component="ul" sx={{ paddingInlineStart: 2.5 }}>
            <li>روی تجهیز متوقف، فقط بازدید ظاهری یا تست بدون کار واقعی «پایش» است.</li>
            <li>اگر کاری انجام داده‌اید (حتی حرکت دادن دوره‌ای دستگاه)، گزارش خرابی با «ادامه کار روی خرابی موجود» ثبت کنید.</li>
            <li>اگر خرابی رفع شده، اول گزارش «رفع خرابی و راه‌اندازی تجهیز» را ثبت کنید.</li>
            <li>اگر مطمئن نیستید، ثبت نکنید و اول وضعیت را بررسی کنید.</li>
          </Typography>
        )}
      </DialogContent>
      <DialogActions>
        {!more && <Button onClick={() => setMore(true)}>اطلاعات بیشتر</Button>}
        <Button color="error" onClick={onContinue}>ادامه ثبت</Button>
        <Button variant="contained" autoFocus onClick={onBack}>بازگشت</Button>
      </DialogActions>
    </Dialog>
  );
}
