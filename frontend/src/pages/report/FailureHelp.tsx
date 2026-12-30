import { Table, TableBody, TableCell, TableHead, TableRow } from "@mui/material";
import { HelpHint } from "../../components/HelpHint";
import { FailureGuide } from "./FailureGuide";

const ROWS = [
  ["کار می‌کرد", "شروع توقف جدید", "توقف شروع می‌شود. علت لازم است. اگر کاری نکرده‌اید، «فقط اعلام توقف»."],
  ["کار می‌کرد", "رفع خرابی در همین گزارش", "توقف با همین گزارش باز و بسته می‌شود. شروع توقف، علت و اقدام لازم است."],
  ["متوقف بود", "ادامه کار روی خرابی موجود", "یک نوبت کاری به توقف اضافه می‌شود. علت و اقدام پرسیده نمی‌شود."],
  ["متوقف بود", "رفع خرابی و راه‌اندازی تجهیز", "توقف بسته می‌شود. اقدام لازم است."],
];

/** Text stand-in for the Supervisor's infographic: the four situations of a failure report. */
export function FailureHelp({ stopped }: { stopped: boolean }) {
  return (
    <HelpHint label="راهنمای وضعیت تجهیز">
      <Table size="small">
        <TableHead><TableRow><TableCell>قبل از کار</TableCell><TableCell>انتخاب شما</TableCell><TableCell>نتیجه</TableCell></TableRow></TableHead>
        <TableBody>{ROWS.map((r) => <TableRow key={r[1]}>{r.map((c) => <TableCell key={c}>{c}</TableCell>)}</TableRow>)}</TableBody>
      </Table>
      <FailureGuide stopped={stopped} />
    </HelpHint>
  );
}
