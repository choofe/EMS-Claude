import { useState } from "react";
import { Button, IconButton, Paper, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, TextField, Tooltip } from "@mui/material";
import AddIcon from "@mui/icons-material/Add";
import DeleteIcon from "@mui/icons-material/DeleteOutline";
import EditIcon from "@mui/icons-material/EditOutlined";
import PowerIcon from "@mui/icons-material/PowerSettingsNewOutlined";
import { unitsApi } from "../../api/resources";
import type { Unit } from "../../api/types";
import { useAuth } from "../../auth/AuthProvider";
import { ConfirmDialog, Empty, ErrorAlert, FormDialog, Loading, StatusChip } from "../../components/common";
import { isManagement } from "../../lib/access";
import { toPersianDigits } from "../../lib/dates";
import { useLoad } from "../../lib/useLoad";

const MAX_UNIT_NAME = 30; // the server's limit
type Dlg = null | { kind: "create" } | { kind: "rename" | "toggle" | "delete"; unit: Unit };

/** Measure units of part lines. Written by MANAGEMENT only; an AUDITOR reads (the server sends him active units only). */
export function UnitsSection() {
  const { user } = useAuth();
  const manage = isManagement(user);
  const { data, error, loading, reload } = useLoad(() => unitsApi.list(manage), [manage]);
  const [dlg, setDlg] = useState<Dlg>(null);
  const [name, setName] = useState("");
  const unit = dlg && dlg.kind !== "create" ? dlg.unit : null;
  const close = () => setDlg(null);
  /** A refusal can mean the row changed elsewhere, so the list is reloaded in both cases. */
  const run = async (action: Promise<unknown>) => { try { await action; } finally { reload(); } };

  return (
    <>
      {manage && <Button variant="contained" startIcon={<AddIcon />} sx={{ mb: 1.5 }} onClick={() => { setName(""); setDlg({ kind: "create" }); }}>واحد جدید</Button>}
      <ErrorAlert error={error} />
      {loading && !data ? <Loading /> : data && data.length === 0 ? <Empty /> : data && (
        <TableContainer component={Paper} variant="outlined">
          <Table size="small">
            <TableHead><TableRow><TableCell>واحد</TableCell>{manage && <><TableCell>دفعات استفاده</TableCell><TableCell>وضعیت</TableCell><TableCell /></>}</TableRow></TableHead>
            <TableBody>
              {data.map((u) => (
                <TableRow key={u.id} hover>
                  <TableCell>{u.name}</TableCell>
                  {manage && (
                    <>
                      <TableCell>{u.usage_count === null ? "—" : toPersianDigits(String(u.usage_count))}</TableCell>
                      <TableCell><StatusChip active={u.is_active} /></TableCell>
                      <TableCell align="right" sx={{ whiteSpace: "nowrap" }}>
                        {u.usage_count === 0 && <Tooltip title="تغییر نام"><IconButton aria-label={`تغییر نام ${u.name}`} onClick={() => { setName(u.name); setDlg({ kind: "rename", unit: u }); }}><EditIcon fontSize="small" /></IconButton></Tooltip>}
                        <Tooltip title={u.is_active ? "غیرفعال‌سازی" : "فعال‌سازی"}><IconButton aria-label={`${u.is_active ? "غیرفعال‌سازی" : "فعال‌سازی"} ${u.name}`} onClick={() => setDlg({ kind: "toggle", unit: u })}><PowerIcon fontSize="small" /></IconButton></Tooltip>
                        {u.usage_count === 0 && <Tooltip title="حذف"><IconButton aria-label={`حذف ${u.name}`} onClick={() => setDlg({ kind: "delete", unit: u })}><DeleteIcon fontSize="small" /></IconButton></Tooltip>}
                      </TableCell>
                    </>
                  )}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
      )}

      <FormDialog open={dlg?.kind === "create" || dlg?.kind === "rename"} title={dlg?.kind === "rename" ? "تغییر نام واحد" : "واحد جدید"}
        onClose={close} submitDisabled={!name.trim()} resetKey={name}
        onSubmit={() => run(dlg?.kind === "rename" ? unitsApi.rename(dlg.unit.id, name) : unitsApi.create(name))}>
        <TextField label="نام واحد" value={name} onChange={(e) => setName(e.target.value)} slotProps={{ htmlInput: { maxLength: MAX_UNIT_NAME } }} />
      </FormDialog>
      <ConfirmDialog open={dlg?.kind === "toggle"} onClose={close} danger={!!unit?.is_active}
        title={unit?.is_active ? "غیرفعال‌سازی" : "فعال‌سازی"}
        text={unit ? `«${unit.name}» ${unit.is_active ? "غیرفعال" : "فعال"} شود؟ گزارش‌های قبلی تغییر نمی‌کنند.` : ""}
        onConfirm={async () => { if (unit) await run(unitsApi.setActive(unit.id, !unit.is_active)); }} />
      <ConfirmDialog open={dlg?.kind === "delete"} onClose={close} danger title="حذف" confirmLabel="حذف"
        text={unit ? `«${unit.name}» برای همیشه حذف شود؟` : ""}
        onConfirm={async () => { if (unit) await run(unitsApi.remove(unit.id)); }} />
    </>
  );
}
