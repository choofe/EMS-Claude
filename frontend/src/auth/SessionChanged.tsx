import { Box, Button, Paper, Typography } from "@mui/material";
import type { SessionChange } from "../lib/tabSession";

const TITLE: Record<SessionChange, string> = {
  switched: "کاربر دیگری وارد شده است",
  signed_out: "نشست شما پایان یافته است",
  no_storage: "ذخیره‌سازی مرورگر در دسترس نیست",
  unsupported: "اتصال یا مرورگر پشتیبانی نمی‌شود",
};

const BODY: Record<SessionChange, string> = {
  switched: "در این مرورگر با حساب دیگری وارد شده‌اند. آنچه پس از این تغییر در این برگه وارد شده ذخیره نمی‌شود.",
  signed_out: "در برگه‌ی دیگری از حساب خارج شده‌اید. آنچه پس از این تغییر در این برگه وارد شده ذخیره نمی‌شود.",
  no_storage: "برای استفاده از سامانه، ذخیره‌ی اطلاعات سایت را در تنظیمات مرورگر مجاز کنید و صفحه را دوباره باز کنید.",
  unsupported: "سامانه فقط روی اتصال امن (HTTPS) و مرورگر به‌روز کار می‌کند (کروم یا اج ۶۹، فایرفاکس ۹۶، سافاری ۱۵٫۴ یا جدیدتر). نشانی را با https باز کنید یا مرورگر را به‌روز کنید.",
};

/** Replaces the whole page, so nothing of the previous account stays on screen or keeps running. */
export function SessionChanged({ kind }: { kind: SessionChange }) {
  return (
    <Box sx={{ display: "grid", placeItems: "center", minHeight: "100vh", p: 2 }}>
      <Paper role="alert" sx={{ p: 3, maxWidth: 420, textAlign: "center" }}>
        <Typography variant="h6" component="h1" gutterBottom>{TITLE[kind]}</Typography>
        <Typography sx={{ mb: 2 }}>{BODY[kind]}</Typography>
        <Button variant="contained" autoFocus onClick={() => window.location.assign("/")}>بازگشت به صفحه‌ی اصلی</Button>
      </Paper>
    </Box>
  );
}
