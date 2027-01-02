import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Box, FormControl, InputLabel, MenuItem, Select, Stack, Tab, Tabs } from "@mui/material";
import { groupsApi, kpiApi, type KpiRange } from "../../api/resources";
import { useAuth } from "../../auth/AuthProvider";
import { ErrorAlert, PageHeader } from "../../components/common";
import { canReport, canViewAdmin, canViewDashboard } from "../../lib/access";
import { defaultRange } from "../../lib/kpi";
import { useLoad } from "../../lib/useLoad";
import { ActivitiesTab } from "./ActivitiesTab";
import { CompareTab } from "./CompareTab";
import { FailureAnalysisTab } from "./FailureAnalysisTab";
import { FailureStateTab } from "./FailureStateTab";
import { FilterRow, useDays, type Days } from "./filters";
import { HoursTab } from "./HoursTab";
import { MyHours, MyPanel } from "./MyPanel";
import { SummaryTab } from "./SummaryTab";
import type { Catalog } from "./parts";

const TABS = { summary: "نمای کلی", state: "وضعیت خرابی", analysis: "تحلیل خرابی", activities: "فعالیت‌ها", hours: "ساعت کار", mine: "ساعت کار من", compare: "مقایسهٔ گروه‌ها" };
type TabKey = keyof typeof TABS;

/** A technician gets only his own hour panel; the statistics tabs are for the others. The server enforces both. */
export function DashboardPage() {
  const { user } = useAuth();
  return canViewDashboard(user) ? <Statistics /> : <MyPanel />;
}

/** «نمای کلی» (counts of people and equipment) is for admin viewers; a comparison needs at least two groups. */
function Statistics() {
  const { user } = useAuth();
  const admin = canViewAdmin(user);
  const compare = admin || (user?.group_ids.length ?? 0) >= 2;
  const keys = (Object.keys(TABS) as TabKey[]).filter((k) => (k === "summary" ? admin : k === "compare" ? compare : k === "mine" ? canReport(user) : true));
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
      {tab === "summary" ? <SummaryTab />
        : tab === "mine" ? <MyHours />
        : <Figures tab={tab} filters={filters} onChange={setFilters} />}
    </>
  );
}

interface Filters extends Days { group: number | "" }

function Figures({ tab, filters, onChange }: { tab: Exclude<TabKey, "summary" | "mine">; filters: Filters; onChange: (f: Filters) => void }) {
  const { user } = useAuth();
  const catalog = useLoad(() => kpiApi.catalog(), []);
  const groups = useLoad(() => groupsApi.list({ limit: 100, offset: 0, include_inactive: true }), []);
  // Convenience only: the server refuses a foreign group by itself.
  const own = (groups.data?.items ?? []).filter((g) => canViewAdmin(user) || user?.group_ids.includes(g.id));
  const days = useDays(filters, (d) => onChange({ ...filters, ...d }));
  // The comparison always takes every group in scope, so it has no group filter.
  const range: KpiRange | null = days.range && { ...days.range, group_id: tab === "compare" || filters.group === "" ? undefined : filters.group };
  const byKey: Catalog = Object.fromEntries((catalog.data ?? []).map((m) => [m.key, m]));
  const shared = range && { range, catalog: byKey };
  return (
    <Stack gap={2}>
      <FilterRow>
        {days.fields}
        {tab !== "compare" && (
          <FormControl size="small" sx={{ minWidth: 200 }}>
            <InputLabel id="kpi-group" shrink>گروه</InputLabel>
            <Select labelId="kpi-group" label="گروه" notched displayEmpty value={filters.group} onChange={(e) => onChange({ ...filters, group: e.target.value as number | "" })}>
              <MenuItem value="">{canViewAdmin(user) ? "همهٔ گروه‌ها" : "همهٔ گروه‌های من"}</MenuItem>
              {own.map((g) => <MenuItem key={g.id} value={g.id}>{g.name}</MenuItem>)}
            </Select>
          </FormControl>
        )}
      </FilterRow>
      <ErrorAlert error={catalog.error ?? groups.error} />
      {days.warning}
      {/* not without the catalog: the help texts and the «آزمایشی» marks come from it */}
      {shared && catalog.data && (
        <Box>
          {tab === "state" && <FailureStateTab {...shared} />}
          {tab === "analysis" && <FailureAnalysisTab {...shared} groups={own} />}
          {tab === "activities" && <ActivitiesTab {...shared} />}
          {tab === "hours" && <HoursTab {...shared} ownGroupsOnly={!canViewAdmin(user)} />}
          {tab === "compare" && <CompareTab {...shared} />}
        </Box>
      )}
    </Stack>
  );
}
