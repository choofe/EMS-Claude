import { useState } from "react";
import { Stack, Typography } from "@mui/material";
import { kpiApi, type KpiRange } from "../../api/resources";
import type { KpiGroup } from "../../api/types";
import { ErrorAlert, Loading } from "../../components/common";
import { faNumber, hoursText, percentText } from "../../lib/kpi";
import { HOUR_HEAD, hourCells } from "./HoursTab";
import { BarList, Section, SimpleTable, Toggle, type Bar, type Catalog } from "./parts";
import { useRangeLoad } from "./useRangeLoad";

const TOP = 3;

/** One bar chart per metric, always in the same group order (most reports first), so a group keeps its place. */
export function CompareTab({ range, catalog }: { range: KpiRange; catalog: Catalog }) {
  const [shown, setShown] = useState<"top" | "all">("top");
  const { data, error } = useRangeLoad(range, () => Promise.all([
    kpiApi.activities({ ...range, period: "month", top: TOP }), kpiApi.failureState({ ...range, period: "month" }), kpiApi.labor({ ...range, period: "month" }),
  ]), []);
  if (error) return <ErrorAlert error={error} />;
  if (!data) return <Loading />;

  const [activities, state, labor] = data;
  // An inactive group with a carried-over stop but no report in the range is known to the failure answer only.
  const reported = new Set(activities.reports.by_group.map((g) => g.group.id));
  const silent = state.by_group.filter((g) => !reported.has(g.group.id)).map((g) => ({ group: g.group, total: 0 }));
  const ranked = [...activities.reports.by_group, ...silent].sort((a, b) => b.total - a.total || a.group.code.localeCompare(b.group.code));
  const rows = shown === "all" ? ranked : ranked.slice(0, TOP);
  if (rows.length === 0) return <Typography color="text.secondary">گروهی برای مقایسه نیست.</Typography>;

  const failures = new Map(state.by_group.map((g) => [g.group.id, g]));
  const hours = new Map(labor.by_group.map((g) => [g.group.id, g]));
  // Groups may share a name: the code then tells them apart.
  const nameOf = (g: KpiGroup) => (ranked.filter((r) => r.group.name === g.name).length > 1 ? `${g.name} (${g.code})` : g.name);
  const bars = (figure: (id: number) => { value: number; text: string }): Bar[] =>
    rows.map(({ group }) => ({ key: String(group.id), label: nameOf(group), ...figure(group.id) }));
  const empty = "داده‌ای نیست.";
  return (
    <Stack gap={2}>
      <Stack direction="row" alignItems="center" gap={1.5} flexWrap="wrap">
        <Toggle label="گروه‌های نمایش‌داده‌شده" value={shown} options={[["top", "۳ گروه پرگزارش"], ["all", "همهٔ گروه‌ها"]]} onChange={setShown} />
        <Typography variant="body2" color="text.secondary">مقایسهٔ گروه‌ها معیار مستقیم بهره‌وری نیست: تعداد و نوع تجهیزات فرق دارد و سرویس دوره‌ای دیده نمی‌شود.</Typography>
      </Stack>

      <Section metric={catalog.report_counts} title="تعداد گزارش‌ها">
        <BarList empty={empty} bars={rows.map((r) => ({ key: String(r.group.id), label: nameOf(r.group), value: r.total, text: faNumber(r.total) }))} />
      </Section>
      <Section metric={catalog.failures_per_equipment} title="خرابی به ازای هر تجهیز">
        <BarList empty={empty} bars={bars((id) => {
          const g = failures.get(id);
          const v = g?.failures_per_equipment ?? null;
          return { value: v ?? 0, text: v === null ? "—" : `${faNumber(v)} (${faNumber(g!.failures)} از ${faNumber(g!.equipment_count)})` };
        })} />
      </Section>
      <Section metric={catalog.availability} title="دسترس‌پذیری">
        <BarList empty={empty} full={1} bars={bars((id) => {
          const g = failures.get(id);
          return { value: g?.availability ?? 0, text: percentText(g?.availability ?? null, (g?.downtime_minutes ?? 0) > 0) };
        })} />
      </Section>
      <Section metric={catalog.stop_to_restore && { ...catalog.stop_to_restore, title_fa: "میانگین توقف تا رفع" }} title="میانگین توقف تا رفع" note="ساعت کاری؛ در پرانتز تعداد توقف بسته">
        <BarList empty={empty} bars={bars((id) => {
          const g = failures.get(id);
          const v = g?.mean_restore_minutes ?? null;
          return { value: v ?? 0, text: v === null ? "—" : `${hoursText(v)} (${faNumber(g!.closed_stops)})` };
        })} />
      </Section>
      <Section metric={catalog.labor_hours} title="ساعت کار">
        <BarList empty={empty} bars={bars((id) => {
          const total = hours.get(id)?.total ?? 0;
          return { value: total, text: hoursText(total) };
        })} />
        <SimpleTable label="ساعت کار گروه‌ها به تفکیک" head={["گروه", ...HOUR_HEAD]}
          rows={rows.map(({ group }) => ({ key: group.id, cells: [nameOf(group), ...hourCells(hours.get(group.id) ?? { failure: 0, monitoring: 0, other: 0, total: 0 })] }))} />
      </Section>
    </Stack>
  );
}
