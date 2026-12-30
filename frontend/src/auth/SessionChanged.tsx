import { Box, Button, Paper, Typography } from "@mui/material";
import type { SessionChange } from "../lib/tabSession";

const TITLE: Record<SessionChange, string> = {
  switched: "کاربر دیگری وارد شده است",
  signed_out: "نشست شما پایان یافته است",
};

/** Replaces the whole page, so nothing of the previous account stays on screen or keeps running. */
export function SessionChanged({ kind }: { kind: SessionChange }) {
  return (
    <Box sx={{ display: "grid", placeItems: "center", minHeight: "100vh", p: 2 }}>
      <Paper role="alert" sx={{ p: 3, maxWidth: 420, textAlign: "center" }}>
        <Typography variant="h6" component="h1" gutterBottom>{TITLE[kind]}</Typography>
        <Typography sx={{ mb: 2 }}>
          {kind === "switched" ? "در این مرورگر با حساب دیگری وارد شده‌اند." : "در برگه‌ی دیگری از حساب خارج شده‌اید."}
          {" "}آنچه پس از این تغییر در این برگه وارد شده ذخیره نمی‌شود.
        </Typography>
        <Button variant="contained" autoFocus onClick={() => window.location.assign("/")}>بازگشت به صفحه‌ی اصلی</Button>
      </Paper>
    </Box>
  );
}
