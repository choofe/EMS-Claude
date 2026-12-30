import { useState } from "react";
import { Alert, Button, IconButton, MenuItem, Paper, Tab, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, Tabs, TextField, Tooltip } from "@mui/material";
import AddIcon from "@mui/icons-material/Add";
import DeleteIcon from "@mui/icons-material/DeleteOutline";
import EditIcon from "@mui/icons-material/EditOutlined";
import PowerIcon from "@mui/icons-material/PowerSettingsNewOutlined";
import { groupsApi, tagListsApi, type ListName } from "../api/resources";
import type { Group, ManagedTagItem } from "../api/types";
import { useAuth } from "../auth/AuthProvider";
import { ConfirmDialog, Empty, ErrorAlert, FormDialog, Loading, PageHeader, StatusChip } from "../components/common";
import { isManagement } from "../lib/access";
import { toPersianDigits } from "../lib/dates";
import { useLoad } from "../lib/useLoad";
import { PartsSection } from "./lists/PartsSection";
import { UnitsSection } from "./lists/UnitsSection";

const LISTS: { name: ListName; label: string }[] = [
  { name: "failure-types", label: "انواع خرابی" },
  { name: "restore-actions", label: "اقدام‌های رفع" },
];
type Tabbed = ListName | "parts" | "units";
const TABS: { name: Tabbed; label: string }[] = [...LISTS, { name: "parts", label: "قطعات" }, { name: "units", label: "واحدها" }];
const MAX_NAME = 50; // the server's limit for a list item name
const ALL_GROUPS = "همهٔ گروه‌ها";
const INACTIVE_GROUP = "گروه غیرفعال";

type Dlg = null | { kind: "create" } | { kind: "rename" | "toggle" | "delete"; item: ManagedTagItem };

export function TagListsPage() {
  const { user } = useAuth();
  const expert = user?.role_code === "EXPERT"; // failure types and parts only: restore actions and units are not his
  const [list, setList] = useState<Tabbed>("failure-types");
  const groups = useLoad(() => groupsApi.list({ limit: 100, offset: 0, include_inactive: true }), []);
  return (
    <>
      <PageHeader title="فهرست‌ها" />
      <Tabs value={list} onChange={(_, v: Tabbed) => setList(v)} sx={{ mb: 2 }} variant="scrollable" allowScrollButtonsMobile>
        {TABS.filter((t) => !expert || t.name === "failure-types" || t.name === "parts").map((t) => <Tab key={t.name} value={t.name} label={t.label} />)}
      </Tabs>
      <ErrorAlert error={groups.error} />
      {/* keyed: rows of one list must never show under another tab while it loads */}
      {list === "parts" ? <PartsSection groups={groups.data?.items ?? []} />
        : list === "units" ? <UnitsSection />
        : <ListSection key={list} list={list} groups={groups.data?.items ?? []} />}
    </>
  );
}

function ListSection({ list, groups }: { list: ListName; groups: Group[] }) {
  const { user } = useAuth();
  const manage = isManagement(user);
  const expert = user?.role_code === "EXPERT";
  const mine = (id: number | null) => id !== null && !!user?.group_ids.includes(id);
  const writable = (i: ManagedTagItem) => manage || (expert && mine(i.group_id));
  const editor = manage || expert; // sees usage, status and inactive items (the server limits them to what he writes)
  const ownGroups = expert ? groups.filter((g) => mine(g.id)) : groups;
  const targets = ownGroups.filter((g) => g.is_active); // where a new item may go
  const grouped = list === "failure-types"; // restore actions are common to every group (the API could scope them; the rule does not)
  const [dlg, setDlg] = useState<Dlg>(null);
  const [name, setName] = useState("");
  const [groupId, setGroupId] = useState(0); // 0 = usable in every group
  const [filter, setFilter] = useState(-1); // -1 = everything, 0 = general only, else one group's own items
  const { data, error, loading, reload } = useLoad(() => tagListsApi.list(list, editor), [list, editor]);

  const item = dlg && dlg.kind !== "create" ? dlg.item : null;
  // the server does not name an EXPERT's deactivated groups, but still returns their items
  const unnamed = [...new Set((data ?? []).flatMap((i) => (i.group_id !== null && !groups.some((g) => g.id === i.group_id) ? [i.group_id] : [])))];
  const shownGroups = [...ownGroups, ...(expert ? unnamed.map((id) => ({ id, name: INACTIVE_GROUP })) : [])];
  const rows = data?.filter((i) => filter === -1 || (i.group_id ?? 0) === filter);
  const groupName = (id: number | null) => (id === null ? ALL_GROUPS : groups.find((g) => g.id === id)?.name ?? (expert ? INACTIVE_GROUP : "—"));
  const close = () => setDlg(null);
  /** A refusal can mean the row changed elsewhere, so the list is reloaded in both cases. */
  const run = async (action: Promise<unknown>) => { try { await action; } finally { reload(); } };

  return (
    <>
      <div style={{ display: "flex", gap: 12, flexWrap: "wrap", alignItems: "center", marginBottom: 12 }}>
        {grouped && <TextField select size="small" label="نمایش" value={filter} onChange={(e) => setFilter(Number(e.target.value))} sx={{ minWidth: 200 }}>
          <MenuItem value={-1}>همهٔ موارد</MenuItem>
          <MenuItem value={0}>فقط مشترک</MenuItem>
          {shownGroups.map((g) => <MenuItem key={g.id} value={g.id}>{g.name}</MenuItem>)}
        </TextField>}
        {(manage || (expert && targets.length > 0)) && (
          <Button variant="contained" startIcon={<AddIcon />} onClick={() => { setName(""); setGroupId(targets.some((g) => g.id === filter) ? filter : manage ? 0 : targets[0].id); setDlg({ kind: "create" }); }}>
            مورد جدید
          </Button>
        )}
      </div>
      <ErrorAlert error={error} />
      {loading && !data ? <Loading /> : rows && rows.length === 0 ? <Empty /> : rows && (
        <TableContainer component={Paper} variant="outlined">
          <Table size="small">
            <TableHead><TableRow><TableCell>نام</TableCell>{grouped && <TableCell>گروه</TableCell>}{editor && <><TableCell>دفعات استفاده</TableCell><TableCell>وضعیت</TableCell><TableCell /></>}</TableRow></TableHead>
            <TableBody>
              {rows.map((i) => (
                <TableRow key={i.id} hover>
                  <TableCell>{i.name}</TableCell>
                  {grouped && <TableCell>{groupName(i.group_id)}</TableCell>}
                  {editor && (
                    <>
                      <TableCell>{i.usage_count === null ? "—" : toPersianDigits(String(i.usage_count))}</TableCell>
                      <TableCell><StatusChip active={i.is_active} /></TableCell>
                      <TableCell align="right" sx={{ whiteSpace: "nowrap" }}>
                        {writable(i) && <>
                        <Tooltip title="تغییر نام"><IconButton aria-label={`تغییر نام ${i.name}`} onClick={() => { setName(i.name); setDlg({ kind: "rename", item: i }); }}><EditIcon fontSize="small" /></IconButton></Tooltip>
                        <Tooltip title={i.is_active ? "غیرفعال‌سازی" : "فعال‌سازی"}><IconButton aria-label={`${i.is_active ? "غیرفعال‌سازی" : "فعال‌سازی"} ${i.name}`} onClick={() => setDlg({ kind: "toggle", item: i })}><PowerIcon fontSize="small" /></IconButton></Tooltip>
                        {i.usage_count === 0 && <Tooltip title="حذف"><IconButton aria-label={`حذف ${i.name}`} onClick={() => setDlg({ kind: "delete", item: i })}><DeleteIcon fontSize="small" /></IconButton></Tooltip>}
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

      <FormDialog open={dlg?.kind === "create" || dlg?.kind === "rename"} title={dlg?.kind === "rename" ? "تغییر نام" : "مورد جدید"}
        onClose={close} submitDisabled={!name.trim()} resetKey={`${name}|${groupId}`}
        onSubmit={() => run(dlg?.kind === "rename" ? tagListsApi.rename(list, dlg.item.id, name) : tagListsApi.create(list, { name, group_id: groupId || null }))}>
        {dlg?.kind === "rename" && !!item?.usage_count && (
          <Alert severity="warning">
            این مورد {toPersianDigits(String(item.usage_count))} بار استفاده شده و نام جدید در گزارش‌های قبلی هم نمایش داده می‌شود. فقط برای اصلاح نگارش تغییر دهید؛ اگر معنا عوض می‌شود، مورد جدید بسازید و این را غیرفعال کنید.
          </Alert>
        )}
        <TextField label="نام" value={name} onChange={(e) => setName(e.target.value)} slotProps={{ htmlInput: { maxLength: MAX_NAME } }} />
        {dlg?.kind === "create" && grouped && (
          <TextField select label="گروه" value={groupId} onChange={(e) => setGroupId(Number(e.target.value))} helperText="پس از ساخت قابل تغییر نیست.">
            {manage && <MenuItem value={0}>{ALL_GROUPS}</MenuItem>}
            {targets.map((g) => <MenuItem key={g.id} value={g.id}>{g.name}</MenuItem>)}
          </TextField>
        )}
      </FormDialog>

      <ConfirmDialog open={dlg?.kind === "toggle"} onClose={close} danger={!!item?.is_active}
        title={item?.is_active ? "غیرفعال‌سازی" : "فعال‌سازی"}
        text={item ? `«${item.name}» ${item.is_active ? "غیرفعال" : "فعال"} شود؟ گزارش‌های قبلی تغییر نمی‌کنند.` : ""}
        onConfirm={async () => { if (item) await run(tagListsApi.setActive(list, item.id, !item.is_active)); }} />

      <ConfirmDialog open={dlg?.kind === "delete"} onClose={close} danger title="حذف" confirmLabel="حذف"
        text={item ? `«${item.name}» برای همیشه حذف شود؟` : ""}
        onConfirm={async () => { if (item) await run(tagListsApi.remove(list, item.id)); }} />
    </>
  );
}
