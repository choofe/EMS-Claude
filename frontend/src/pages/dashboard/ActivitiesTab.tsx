import { useState } from "react";
import { Link as RouterLink } from "react-router-dom";
import { Box, Stack } from "@mui/material";
import { kpiApi, type KpiRange } from "../../api/resources";
import type { KpiKindCounts, KpiPeriod } from "../../api/types";
import { ErrorAlert, Loading, Ltr } from "../../components/common";
import { bucketLabel, faNumber } from "../../lib/kpi";
import { BarList, Figure, PERIODS, Section, SimpleTable, Toggle, type Catalog } from "./parts";
import { useRangeLoad } from "./useRangeLoad";

export const KINDS: [keyof KpiKindCounts, string][] = [
  ["failure", "خرابی"], ["monitoring", "پایش"], ["topic", "موضوعی"], ["material_request", "درخواست متریال"], ["other", "سایر (انواع قدیمی)"],
];
const HEAD = [...KINDS.map(([, name]) => name), "مجموع", "نشست تعمیر"];
const cells = (c: KpiKindCounts, sessions: number) => [...KINDS.map(([k]) => faNumber(c[k])), faNumber(c.total), faNumber(sessions)];

export function ActivitiesTab({ range, catalog }: { range: KpiRange; catalog: Catalog }) {
  const [period, setPeriod] = useState<KpiPeriod>("month");
  const [top, setTop] = useState(3);
  const { data, error } = useRangeLoad(range, () => kpiApi.activities({ ...range, period, top }), [period, top]);
  if (error) return <ErrorAlert error={error} />;
  if (!data) return <Loading />;

  const { reports, repair_sessions: sessions } = data;
  const sessionsAt = Object.fromEntries(sessions.series.map((p) => [p.key, p.count]));
  const sessionsOf = Object.fromEntries(sessions.by_group.map((g) => [g.group.id, g.count]));
  return (
    <Stack gap={2}>
      <Box sx={{ display: "grid", gap: 1.5, gridTemplateColumns: { xs: "1fr 1fr", md: "repeat(4, 1fr)" } }}>
        <Figure metric={catalog.report_counts} title="مجموع گزارش‌ها" value={faNumber(reports.total)} />
        {KINDS.map(([key, name]) => <Figure key={key} title={name} value={faNumber(reports[key])} />)}
        <Figure metric={catalog.repair_sessions} title="نشست‌های تعمیر" value={faNumber(sessions.total)} />
      </Box>

      <Section title="گزارش‌ها به تفکیک دوره" actions={<Toggle label="دورهٔ گزارش‌ها" value={period} options={PERIODS} onChange={setPeriod} />}>
        <SimpleTable label="گزارش‌ها به تفکیک دوره" head={["دوره", ...HEAD]}
          rows={reports.series.map((p) => ({ key: p.key, cells: [bucketLabel(p.key), ...cells(p, sessionsAt[p.key] ?? 0)] }))} />
      </Section>

      {range.group_id === undefined && (
        <Section title="گزارش‌ها به تفکیک گروه">
          <SimpleTable label="گزارش‌ها به تفکیک گروه" head={["گروه", ...HEAD]}
            rows={reports.by_group.map((g) => ({ key: g.group.id, cells: [g.group.name, ...cells(g, sessionsOf[g.group.id] ?? 0)] }))} />
        </Section>
      )}

      <Section metric={catalog.requested_parts} title="تجهیزات پرمصرف در درخواست قطعه" note="عدد: تعداد ردیف‌های قطعه"
        actions={<Toggle label="تعداد تجهیزات پرمصرف" value={top} options={[[3, "۳"], [5, "۵"]]} onChange={setTop} />}>
        <BarList empty="در این بازه درخواست قطعه‌ای برای تجهیزی نیست." bars={data.requested_parts.map((r) => ({
          key: String(r.equipment.id), value: r.lines, text: faNumber(r.lines),
          label: <RouterLink to={`/equipment/${r.equipment.id}`}><Ltr>{r.equipment.code}</Ltr></RouterLink>,
        }))} />
      </Section>
    </Stack>
  );
}
