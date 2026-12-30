import { useState } from "react";
import { Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, Stack, ToggleButton, ToggleButtonGroup, Typography } from "@mui/material";

type Out = { tone: "warning" | "success"; choice: string; text: string; note?: string };
type Path = { steps: [string, string][]; outs: Out[] };

const WORKING: Path = {
  steps: [["تشخیص زمان توقف", "توقف همین الان رخ داده یا چند ساعت قبل؟ زمان واقعی شروع توقف را ثبت کنید."], ["انجام تعمیرات", "کار فنی روی تجهیز."]],
  outs: [
    { tone: "warning", choice: "هنوز متوقف است: «شروع توقف جدید»", text: "خرابی ثبت می‌شود و توقف باز می‌ماند.", note: "اگر کاری انجام نشده، «فقط اعلام توقف» را بزنید (بدون پایان کار و ساعت نفرات)." },
    { tone: "success", choice: "راه افتاد: «رفع خرابی در همین گزارش»", text: "شروع و پایان توقف در یک گزارش ثبت می‌شود." },
  ],
};
const STOPPED: Path = {
  steps: [["بررسی توقف موجود", "توقف این تجهیز قبلاً در سیستم ثبت شده است."], ["انجام تعمیرات", "کار روی خرابی ثبت‌شدهٔ قبلی."]],
  outs: [
    { tone: "warning", choice: "هنوز متوقف است: «ادامه کار روی خرابی موجود»", text: "گزارش به توقف قبلی وصل می‌شود و توقف باز می‌ماند." },
    { tone: "success", choice: "راه افتاد: «رفع خرابی و راه‌اندازی تجهیز»", text: "گزارش به توقف قبلی وصل می‌شود و آن را خاتمه می‌دهد." },
  ],
};

/** The graphic guide: one path at a time (phone first), opened on the equipment's present state. No images. */
export function FailureGuide({ stopped }: { stopped: boolean }) {
  const [open, setOpen] = useState(false);
  const [isStopped, setStopped] = useState(stopped);
  const path = isStopped ? STOPPED : WORKING;
  const steps: [string, string][] = [...path.steps, ["وضعیت تجهیز بعد از کار", ""]];
  return (
    <>
      <Button variant="outlined" sx={{ mt: 2 }} onClick={() => { setStopped(stopped); setOpen(true); }}>راهنمای بیشتر (گرافیکی)</Button>
      <Dialog open={open} onClose={() => setOpen(false)} maxWidth="xs" fullWidth aria-labelledby="failure-guide-title">
        <DialogTitle id="failure-guide-title">راهنمای ثبت گزارش خرابی</DialogTitle>
        <DialogContent>
          <ToggleButtonGroup exclusive fullWidth color="primary" value={isStopped} onChange={(_, v: boolean | null) => { if (v !== null) setStopped(v); }} sx={{ mb: 2 }}>
            <ToggleButton value={false}>تجهیز کار می‌کرد</ToggleButton>
            <ToggleButton value={true}>تجهیز متوقف بود</ToggleButton>
          </ToggleButtonGroup>
          {steps.map(([title, text], i) => (
            <Stack key={title} direction="row" gap={1.5}>
              <Stack alignItems="center">
                <Box sx={{ width: 32, height: 32, flexShrink: 0, borderRadius: "50%", border: 2, borderColor: "primary.main", color: "primary.main", display: "grid", placeItems: "center", fontWeight: 700 }}>{(i + 1).toLocaleString("fa-IR")}</Box>
                {i < steps.length - 1 && <Box sx={{ flex: 1, borderInlineStart: 2, borderColor: "primary.main" }} />}
              </Stack>
              <Box sx={{ pb: 2, flex: 1 }}>
                <Typography fontWeight={700}>{title}</Typography>
                <Typography variant="body2" color="text.secondary">{text}</Typography>
                {i === steps.length - 1 && path.outs.map((o) => (
                  <Box key={o.choice} sx={{ mt: 1, p: 1.5, borderRadius: 1, borderInlineStart: 5, borderColor: `${o.tone}.main`, bgcolor: "action.hover" }}>
                    <Typography variant="body2" fontWeight={700} color={`${o.tone}.dark`}>{o.choice}</Typography>
                    <Typography variant="body2">{o.text}</Typography>
                    {o.note && <Typography variant="body2" sx={{ mt: 1, pt: 1, borderTop: "1px dashed", borderColor: "divider" }}>{o.note}</Typography>}
                  </Box>
                ))}
              </Box>
            </Stack>
          ))}
          <Typography variant="body2" fontWeight={700}>زمان شروع توقف با زمان شروع کار یکی نیست.</Typography>
        </DialogContent>
        <DialogActions><Button onClick={() => setOpen(false)}>بستن</Button></DialogActions>
      </Dialog>
    </>
  );
}
