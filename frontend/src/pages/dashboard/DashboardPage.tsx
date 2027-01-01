import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Alert, Box, FormControl, InputLabel, MenuItem, Select, Stack, Tab, Tabs, TextField } from "@mui/material";
import { groupsApi, kpiApi, type KpiRange } from "../../api/resources";
import { useAuth } from "../../auth/AuthProvider";
import { ErrorAlert, PageHeader } from "../../components/common";
import { canViewAdmin } from "../../lib/access";
import { apiDay, defaultRange } from "../../lib/kpi";
import { useLoad } from "../../lib/useLoad";
import { FailureAnalysisTab } from "./FailureAnalysisTab";
import { FailureStateTab } from "./FailureStateTab";
import { SummaryTab } from "./SummaryTab";
import type { Catalog } from "./parts";

const TABS = { summary: "نمای کلی", state: "وضعیت خرابی", analysis: "تحلیل خرابی" };
type TabKey = keyof typeof TABS;

/** «نمای کلی» (counts of people and equipment) is for admin viewers; the failure tabs also for an EXPERT. */
export function DashboardPage() {
  const { user } = useAuth();
  const admin = canViewAdmin(user);
  const keys: TabKey[] = admin ? ["summary", "state", "analysis"] : ["state", "analysis"];
  const [params, setParams] = useSearchParams();
  const tab = keys.find((k) => k === params.get("tab")) ?? keys[0];

  // The filters live here, so that they stay when the tab changes.
  const [filters, setFilters] = useState(() => ({ ...defaultRange(), group: "" as number | "" }));
  return (
    <>
      <PageHeader title="داشبورد" />
      <Tabs value={tab} onChange={(_, v) => setParams({ tab: v as string }, { replace: true })} variant="scrollable" allowScrollButtonsMobile sx={{ mb: 2 }}>
        {keys.map((k) => <Tab key={k} value={k} label={TABS[k]} />)}
      </Tabs>
      {tab === "summary" ? <SummaryTab /> : <Failures tab={tab} filters={filters} onChange={setFilters} />}
    </>
  );
}

interface Filters { from: string; to: string; group: number | "" }

function Failures({ tab, filters, onChange }: { tab: "state" | "analysis"; filters: Filters; onChange: (f: Filters) => void }) {
  const { user } = useAuth();
  const catalog = useLoad(() => kpiApi.catalog(), []);
  const groups = useLoad(() => groupsApi.list({ limit: 100, offset: 0, include_inactive: true }), []);
  // Convenience only: the server refuses a foreign group by itself.
  const own = (groups.data?.items ?? []).filter((g) => canViewAdmin(user) || user?.group_ids.includes(g.id));

  const from = apiDay(filters.from);
  const to = apiDay(filters.to);
  const reversed = from !== null && to !== null && from > to;
  const range: KpiRange | null = from && to && !reversed ? { date_from: from, date_to: to, group_id: filters.group === "" ? undefined : filters.group } : null;
  const byKey: Catalog = Object.fromEntries((catalog.data ?? []).map((m) => [m.key, m]));
  const dateField = (key: "from" | "to", label: string, bad: boolean) => (
    <TextField size="small" label={label} value={filters[key]} error={bad} helperText={bad ? "تاریخ شمسی معتبر نیست (مثل ۱۴۰۵/۰۷/۲۵)" : undefined}
      onChange={(e) => onChange({ ...filters, [key]: e.target.value })} slotProps={{ htmlInput: { dir: "ltr", inputMode: "numeric" } }} />
  );
  return (
    <Stack gap={2}>
      <Stack direction={{ xs: "column", sm: "row" }} gap={1.5}>
        {dateField("from", "از تاریخ (شمسی)", from === null)}
        {dateField("to", "تا تاریخ (شمسی)", to === null)}
        <FormControl size="small" sx={{ minWidth: 200 }}>
          <InputLabel id="kpi-group" shrink>گروه</InputLabel>
          <Select labelId="kpi-group" label="گروه" notched displayEmpty value={filters.group} onChange={(e) => onChange({ ...filters, group: e.target.value as number | "" })}>
            <MenuItem value="">{canViewAdmin(user) ? "همهٔ گروه‌ها" : "همهٔ گروه‌های من"}</MenuItem>
            {own.map((g) => <MenuItem key={g.id} value={g.id}>{g.name}</MenuItem>)}
          </Select>
        </FormControl>
      </Stack>
      <ErrorAlert error={catalog.error ?? groups.error} />
      {reversed && <Alert severity="error">تاریخ شروع بعد از تاریخ پایان است.</Alert>}
      {/* not without the catalog: the help texts and the «آزمایشی» marks come from it */}
      {range && catalog.data && (
        <Box>
          {tab === "state" ? <FailureStateTab range={range} catalog={byKey} /> : <FailureAnalysisTab range={range} catalog={byKey} groups={own} />}
        </Box>
      )}
    </Stack>
  );
}
