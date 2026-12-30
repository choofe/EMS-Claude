import { Alert, Button, Paper, Stack, TextField, Typography } from "@mui/material";
import { PartLinesSection } from "./PartLinesSection";
import type { PendingRequest } from "./reportForm";

/**
 * The material request composed inside its base report. Equipment, group, stop and time are the base report's.
 * While the base cannot carry it (`eligible` false) the content is only kept; the author is asked again at submit.
 */
export function AttachedRequestSection({ request, eligible, place, groupId, reload, error, onChange, onDelete }: {
  request: PendingRequest; eligible: boolean; place: string; groupId: number | null; reload: number; error?: string;
  onChange: (request: PendingRequest) => void; onDelete: () => void;
}) {
  return (
      <Paper variant="outlined" sx={{ p: 1.5, borderColor: eligible ? "info.main" : "warning.main" }} role="region" aria-label="درخواست قطعهٔ همراه">
        <Stack gap={1.5}>
          <Stack direction="row" justifyContent="space-between" alignItems="center" gap={1}>
            <Typography variant="subtitle2">درخواست قطعه، همراه این گزارش</Typography>
            <Button color="error" size="small" onClick={onDelete}>حذف درخواست</Button>
          </Stack>
          {eligible ? (
            <>
              <Typography variant="body2" color="text.secondary">{place ? `${place}. ` : ""}با ثبت گزارش، یک «درخواست متریال» جدا با شمارهٔ خودش ثبت می‌شود.</Typography>
              <TextField label="شرح درخواست" multiline minRows={2} value={request.description} onChange={(e) => onChange({ ...request, description: e.target.value })} />
              <PartLinesSection title="اقلام درخواستی" rows={request.parts} groupId={groupId} reload={reload} onChange={(parts) => onChange({ ...request, parts })} />
              {error && <Typography variant="body2" color="error">{error}</Typography>}
            </>
          ) : (
            <Alert severity="warning">
              در وضعیت فعلی این گزارش نمی‌توان همراهش قطعه درخواست کرد (فقط گزارش موضوعی، یا کار روی توقفی که باز می‌ماند). برای درخواست، جداگانه «درخواست متریال» ثبت کنید. اطلاعات واردشده تا زمان ثبت نگه داشته می‌شود.
            </Alert>
          )}
        </Stack>
      </Paper>
  );
}
