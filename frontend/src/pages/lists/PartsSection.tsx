import { useEffect, useState } from "react";
import { Alert, Button, IconButton, MenuItem, Paper, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, TextField, Tooltip, Typography } from "@mui/material";
import AddIcon from "@mui/icons-material/Add";
import DeleteIcon from "@mui/icons-material/DeleteOutline";
import EditIcon from "@mui/icons-material/EditOutlined";
import PowerIcon from "@mui/icons-material/PowerSettingsNewOutlined";
import { partsApi, unitsApi } from "../../api/resources";
import { ApiError } from "../../api/http";
import type { Group, MergeCandidate, Part, SimilarPart } from "../../api/types";
import { useAuth } from "../../auth/AuthProvider";
import { ConfirmDialog, Empty, ErrorAlert, FormDialog, Loading, StatusChip } from "../../components/common";
import { isManagement } from "../../lib/access";
import { toPersianDigits } from "../../lib/dates";
import { useLoad } from "../../lib/useLoad";

const MAX_PART_NAME = 80; // the server's limit
const GENERAL = "عمومی";
const SIMILAR_WAIT_MS = 300;

type Dlg = null | { kind: "create" } | { kind: "edit" | "toggle" | "delete"; part: Part };
interface Merge { name: string; unitId: number; found: MergeCandidate[]; stale?: boolean }

/** Names close to the typed one, in the general list and every group. A hint only: a failed lookup shows nothing. */
function useSimilar(name: string | null) {
  const [found, setFound] = useState<{ name: string; items: SimilarPart[] } | null>(null);
  useEffect(() => {
    if (!name || name.length < 2) return;
    let alive = true;
    const timer = setTimeout(() => {
      partsApi.similar(name).then((items) => { if (alive) setFound({ name, items }); }).catch(() => undefined);
    }, SIMILAR_WAIT_MS);
    return () => { alive = false; clearTimeout(timer); };
  }, [name]);
  return found && found.name === name ? found.items : []; // never the hint of an earlier text
}

/**
 * Consumable parts. MANAGEMENT writes everything and merges group parts into a new general one; an EXPERT writes his own
 * groups' parts and may only add to the general list; an AUDITOR reads. The server enforces all of it.
 */
export function PartsSection({ groups }: { groups: Group[] }) {
  const { user } = useAuth();
  const manage = isManagement(user);
  const expert = user?.role_code === "EXPERT";
  const editor = manage || expert;
  const mine = (id: number | null) => id !== null && !!user?.group_ids.includes(id);
  const writable = (p: Part) => manage || (expert && mine(p.group_id));

  const parts = useLoad(() => partsApi.list(editor), [editor]);
  const units = useLoad(() => unitsApi.list(false), []); // active units: the only ones that may be chosen
  const [dlg, setDlg] = useState<Dlg>(null);
  const [merge, setMerge] = useState<Merge | null>(null);
  const [name, setName] = useState("");
  const [unitId, setUnitId] = useState(0);
  const [groupId, setGroupId] = useState(0); // 0 = the general list
  const [filter, setFilter] = useState(-1); // -1 = everything, 0 = general, else one group
  const [query, setQuery] = useState("");

  const part = dlg && dlg.kind !== "create" ? dlg.part : null;
  const ownGroups = expert ? groups.filter((g) => mine(g.id)) : groups;
  const targets = ownGroups.filter((g) => g.is_active);
  const groupName = (p: { group_id: number | null; group_code: string | null }) =>
    p.group_id === null ? GENERAL : groups.find((g) => g.id === p.group_id)?.name ?? p.group_code ?? "—";
  // the server does not name an EXPERT's deactivated groups, but still returns their parts: they stay filterable
  const unnamed = new Map((parts.data ?? []).filter((p) => expert && mine(p.group_id) && !groups.some((g) => g.id === p.group_id))
    .map((p) => [p.group_id as number, p.group_code ?? "—"]));
  const filterGroups = [...ownGroups, ...[...unnamed].map(([id, code]) => ({ id, name: `${code} (غیرفعال)` }))];
  const needle = query.trim().toLocaleLowerCase();
  const rows = parts.data?.filter((p) => (filter === -1 || (p.group_id ?? 0) === filter) && p.name.toLocaleLowerCase().includes(needle));
  const formOpen = dlg?.kind === "create" || dlg?.kind === "edit";
  const similar = useSimilar(formOpen && editor && name.trim() !== part?.name ? name.trim() : null);
  const unitOptions = units.data ?? [];
  const keptUnit = part && units.data && !units.data.some((u) => u.id === part.unit_id) ? part : null; // its unit is inactive
  const close = () => setDlg(null);
  const run = async (action: Promise<unknown>) => { try { await action; } finally { parts.reload(); } };

  async function askMerge(value: string, unit: number) {
    const found = await partsApi.mergePreview(value);
    if (found.length) setMerge({ name: value, unitId: unit, found });
    return found;
  }

  async function save() {
    if (dlg?.kind === "edit") {
      const body = { ...(name.trim() !== dlg.part.name ? { name } : {}), ...(unitId !== dlg.part.unit_id ? { unit_id: unitId } : {}) };
      if (Object.keys(body).length) await run(partsApi.update(dlg.part.id, body));
      return;
    }
    const body = { name, unit_id: unitId, group_id: groupId || null };
    const merging = manage && !groupId;
    if (merging && (await askMerge(name, unitId)).length) return; // the merge dialog takes over
    try {
      await run(partsApi.create(body));
    } catch (e) {
      // a group got this name between the preview and the save
      if (!(merging && e instanceof ApiError && e.code === "part_merge_required") || !(await askMerge(name, unitId)).length) throw e;
    }
  }

  async function confirmMerge() {
    if (!merge) return;
    try {
      await run(partsApi.create({ name: merge.name, unit_id: merge.unitId, group_id: null, merge_part_ids: merge.found.map((p) => p.id) }));
    } catch (e) {
      // show what exists NOW; the manager confirms again (nothing was merged)
      if (e instanceof ApiError && e.code === "part_merge_stale") {
        setMerge({ ...merge, stale: true }); // blocks confirming the old list, also when the reload below fails
        setMerge({ ...merge, found: await partsApi.mergePreview(merge.name), stale: false });
      }
      throw e;
    }
  }

  return (
    <>
      <div style={{ display: "flex", gap: 12, flexWrap: "wrap", alignItems: "center", marginBottom: 12 }}>
        <TextField select size="small" label="نمایش" value={filter} onChange={(e) => setFilter(Number(e.target.value))} sx={{ minWidth: 200 }}>
          <MenuItem value={-1}>همهٔ قطعات</MenuItem>
          <MenuItem value={0}>فقط عمومی</MenuItem>
          {filterGroups.map((g) => <MenuItem key={g.id} value={g.id}>{g.name}</MenuItem>)}
        </TextField>
        <TextField size="small" label="جستجوی نام" value={query} onChange={(e) => setQuery(e.target.value)} />
        {editor && (
          <Button variant="contained" startIcon={<AddIcon />} onClick={() => {
            setName(""); setUnitId(0); setGroupId(targets.some((g) => g.id === filter) ? filter : 0); setDlg({ kind: "create" });
          }}>قطعهٔ جدید</Button>
        )}
      </div>
      <ErrorAlert error={parts.error ?? units.error} />
      {parts.loading && !parts.data ? <Loading /> : rows && rows.length === 0 ? <Empty /> : rows && (
        <TableContainer component={Paper} variant="outlined">
          <Table size="small">
            <TableHead><TableRow><TableCell>نام</TableCell><TableCell>واحد</TableCell><TableCell>گروه</TableCell>{editor && <><TableCell>وضعیت</TableCell><TableCell /></>}</TableRow></TableHead>
            <TableBody>
              {rows.map((p) => (
                <TableRow key={p.id} hover>
                  <TableCell>{p.name}</TableCell>
                  <TableCell>{p.unit_name}</TableCell>
                  <TableCell>{groupName(p)}</TableCell>
                  {editor && (
                    <>
                      <TableCell><StatusChip active={p.is_active} /></TableCell>
                      <TableCell align="right" sx={{ whiteSpace: "nowrap" }}>
                        {writable(p) && <>
                          <Tooltip title="ویرایش"><IconButton aria-label={`ویرایش ${p.name}`} onClick={() => { setName(p.name); setUnitId(p.unit_id); setDlg({ kind: "edit", part: p }); }}><EditIcon fontSize="small" /></IconButton></Tooltip>
                          <Tooltip title={p.is_active ? "غیرفعال‌سازی" : "فعال‌سازی"}><IconButton aria-label={`${p.is_active ? "غیرفعال‌سازی" : "فعال‌سازی"} ${p.name}`} onClick={() => setDlg({ kind: "toggle", part: p })}><PowerIcon fontSize="small" /></IconButton></Tooltip>
                          <Tooltip title="حذف"><IconButton aria-label={`حذف ${p.name}`} onClick={() => setDlg({ kind: "delete", part: p })}><DeleteIcon fontSize="small" /></IconButton></Tooltip>
                        </>}
                      </TableCell>
                    </>
                  )}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
      )}

      <FormDialog open={formOpen} title={dlg?.kind === "edit" ? "ویرایش قطعه" : "قطعهٔ جدید"} onClose={close}
        submitDisabled={!name.trim() || !unitId} resetKey={`${name}|${unitId}|${groupId}`} onSubmit={save}>
        <TextField label="نام قطعه" value={name} onChange={(e) => setName(e.target.value)} slotProps={{ htmlInput: { maxLength: MAX_PART_NAME } }} />
        {similar.length > 0 && (
          <Alert severity="warning">
            نام‌های مشابه:
            {similar.map((s, i) => <Typography key={i} variant="body2">{s.name} — {groupName(s)}، {s.unit_name}{s.is_active ? "" : "، غیرفعال"}</Typography>)}
          </Alert>
        )}
        <TextField select label="واحد" value={unitId || ""} onChange={(e) => setUnitId(Number(e.target.value))}
          helperText={units.data?.length === 0 ? "هنوز واحدی ثبت نشده است؛ مدیر باید در تب «واحدها» اضافه کند." : undefined}>
          {keptUnit && <MenuItem value={keptUnit.unit_id}>{keptUnit.unit_name} (غیرفعال)</MenuItem>}
          {unitOptions.map((u) => <MenuItem key={u.id} value={u.id}>{u.name}</MenuItem>)}
        </TextField>
        {dlg?.kind === "create" && (
          <TextField select label="گروه" value={groupId} onChange={(e) => setGroupId(Number(e.target.value))}
            helperText={expert && !groupId ? "قطعهٔ عمومی را بعداً فقط مدیر می‌تواند ویرایش کند." : "پس از ساخت قابل تغییر نیست."}>
            <MenuItem value={0}>{GENERAL}</MenuItem>
            {targets.map((g) => <MenuItem key={g.id} value={g.id}>{g.name}</MenuItem>)}
          </TextField>
        )}
        {dlg?.kind === "edit" && <Typography variant="body2" color="text.secondary">نام جدید در گزارش‌های قبلی هم دیده می‌شود؛ واحد ردیف‌های قبلی تغییر نمی‌کند.</Typography>}
      </FormDialog>

      <FormDialog open={merge !== null} title="ادغام در فهرست عمومی" submitLabel="ادغام" danger submitDisabled={!!merge?.stale} onClose={() => setMerge(null)} onSubmit={confirmMerge}>
        {merge && (
          <>
            <Typography>قطعهٔ عمومی «{merge.name}» با واحد «{unitOptions.find((u) => u.id === merge.unitId)?.name}» ساخته می‌شود و این قطعات گروهی حذف می‌شوند:</Typography>
            {merge.found.map((p) => (
              <Typography key={p.id} variant="body2">
                {groupName(p)}: {p.name} ({p.unit_name}{p.is_active ? "" : "، غیرفعال"}) — {toPersianDigits(String(p.usage_count))} ردیف گزارش
              </Typography>
            ))}
            {merge.stale && <Alert severity="error">این فهرست قدیمی است. اگر به‌روز نشد، پنجره را ببندید و دوباره اقدام کنید.</Alert>}
            <Alert severity="warning">ردیف‌های گزارش به قطعهٔ عمومی منتقل می‌شوند و واحد خود را نگه می‌دارند. این کار برگشت‌پذیر نیست.</Alert>
          </>
        )}
      </FormDialog>

      <ConfirmDialog open={dlg?.kind === "toggle"} onClose={close} danger={!!part?.is_active}
        title={part?.is_active ? "غیرفعال‌سازی" : "فعال‌سازی"}
        text={part ? `«${part.name}» ${part.is_active ? "غیرفعال" : "فعال"} شود؟ گزارش‌های قبلی تغییر نمی‌کنند.` : ""}
        onConfirm={async () => { if (part) await run(partsApi.setActive(part.id, !part.is_active)); }} />
      <ConfirmDialog open={dlg?.kind === "delete"} onClose={close} danger title="حذف" confirmLabel="حذف"
        text={part ? `«${part.name}» برای همیشه حذف شود؟ قطعه‌ای که در گزارشی استفاده شده حذف نمی‌شود.` : ""}
        onConfirm={async () => { if (part) await run(partsApi.remove(part.id)); }} />
    </>
  );
}
