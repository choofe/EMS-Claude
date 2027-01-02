import { useState } from "react";
import { Alert, Box, Stack } from "@mui/material";
import { kpiApi, type KpiRange } from "../../api/resources";
import type { KpiHours, KpiPeriod } from "../../api/types";
import { ErrorAlert, Loading } from "../../components/common";
import { bucketLabel, faNumber, hoursText } from "../../lib/kpi";
import { Figure, PERIODS, Section, SimpleTable, Toggle, type Catalog } from "./parts";
import { useRangeLoad } from "./useRangeLoad";

export const HOUR_KINDS: [keyof KpiHours, string][] = [["failure", "خرابی"], ["monitoring", "پایش"], ["other", "سایر"]];
export const HOUR_HEAD = [...HOUR_KINDS.map(([, name]) => name), "مجموع"];
export const hourCells = (h: KpiHours) => [...HOUR_KINDS.map(([k]) => hoursText(h[k])), hoursText(h.total)];

export function HoursTab({ range, catalog, ownGroupsOnly }: { range: KpiRange; catalog: Catalog; ownGroupsOnly: boolean }) {
  const [period, setPeriod] = useState<KpiPeriod>("month");
  const { data, error } = useRangeLoad(range, () => kpiApi.labor({ ...range, period }), [period]);
  if (error) return <ErrorAlert error={error} />;
  if (!data) return <Loading />;

  return (
    <Stack gap={2}>
      <Alert severity="info">
        ساعت‌ها نفر-ساعت‌اند و سرویس دوره‌ای در آن‌ها نیست.
        {ownGroupsOnly && " ساعت هر نفر فقط از گزارش‌های گروه‌های شماست؛ کار او در گروه‌های دیگر اینجا نیست."}
      </Alert>
      <Box sx={{ display: "grid", gap: 1.5, gridTemplateColumns: { xs: "1fr 1fr", md: "repeat(4, 1fr)" } }}>
        <Figure metric={catalog.labor_hours} title="مجموع ساعت کار" value={hoursText(data.total)} />
        {HOUR_KINDS.map(([key, name]) => <Figure key={key} title={`ساعت ${name}`} value={hoursText(data[key])} />)}
      </Box>

      <Section title="ساعت کار به تفکیک دوره" actions={<Toggle label="دورهٔ ساعت کار" value={period} options={PERIODS} onChange={setPeriod} />}>
        <SimpleTable label="ساعت کار به تفکیک دوره" head={["دوره", ...HOUR_HEAD]}
          rows={data.series.map((p) => ({ key: p.key, cells: [bucketLabel(p.key), ...hourCells(p)] }))} />
      </Section>

      {range.group_id === undefined && (
        <Section title="ساعت کار به تفکیک گروه">
          <SimpleTable label="ساعت کار به تفکیک گروه" head={["گروه", ...HOUR_HEAD]}
            rows={data.by_group.map((g) => ({ key: g.group.id, cells: [g.group.name, ...hourCells(g)] }))} />
        </Section>
      )}

      <Section title="ساعت کار به تفکیک فرد" note={`${faNumber(data.people.length)} نفر`}>
        <SimpleTable label="ساعت کار به تفکیک فرد" head={["نام", ...HOUR_HEAD]}
          rows={data.people.map((p) => ({ key: p.user.id, cells: [p.user.full_name, ...hourCells(p)] }))} />
      </Section>
    </Stack>
  );
}
