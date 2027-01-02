import { useState } from "react";
import { Box, Stack, Typography } from "@mui/material";
import { kpiApi, type KpiRange } from "../../api/resources";
import type { KpiPeriod } from "../../api/types";
import { ErrorAlert, Loading, Ltr, PageHeader } from "../../components/common";
import { bucketLabel, faNumber, hoursText, recentRange } from "../../lib/kpi";
import { useLoad } from "../../lib/useLoad";
import { KINDS } from "./ActivitiesTab";
import { FilterRow, useDays } from "./filters";
import { HOUR_KINDS } from "./HoursTab";
import { Figure, PERIODS, Section, SimpleTable, Toggle, type Catalog } from "./parts";
import { useRangeLoad } from "./useRangeLoad";

/** A technician's own hours and the reports he created. No figure of any other person is requested or shown. */
export function MyPanel() {
  return (
    <>
      <PageHeader title="ساعت کار من" />
      <MyHours limited />
    </>
  );
}

/** The same panel is a tab for an EXPERT and a manager; `limited` = the technician's 60-day window. */
export function MyHours({ limited = false }: { limited?: boolean }) {
  const [dates, setDates] = useState(() => recentRange());
  const days = useDays(dates, setDates);
  const catalog = useLoad(() => kpiApi.catalog(), []);
  const byKey: Catalog = Object.fromEntries((catalog.data ?? []).map((m) => [m.key, m]));
  return (
    <Stack gap={2}>
      <FilterRow>{days.fields}</FilterRow>
      <Typography variant="body2" color="text.secondary">{limited && "بازه حداکثر ۶۰ روز است. "}سرویس دوره‌ای در این ساعت‌ها نیست.</Typography>
      <ErrorAlert error={catalog.error} />
      {days.warning}
      {days.range && catalog.data && <MyFigures range={days.range} catalog={byKey} />}
    </Stack>
  );
}

function MyFigures({ range, catalog }: { range: KpiRange; catalog: Catalog }) {
  const [period, setPeriod] = useState<KpiPeriod>("day");
  const { data, error } = useRangeLoad(range, () => kpiApi.myLabor({ ...range, period }), [period]);
  if (error) return <ErrorAlert error={error} />;
  if (!data) return <Loading />;

  const worked = data.series.filter((p) => p.total_minutes > 0);
  return (
    <Stack gap={2}>
      <Box sx={{ display: "grid", gap: 1.5, gridTemplateColumns: { xs: "1fr", sm: "repeat(3, 1fr)" } }}>
        <Figure metric={catalog.my_hours} title="مجموع ساعت من" value={hoursText(data.total_minutes)}
          sample={HOUR_KINDS.map(([k, name]) => `${name}: ${hoursText(data.by_kind[k])}`).join("، ")} />
        <Figure title="در گروه‌های عضو" value={hoursText(data.member_minutes)} />
        <Figure title="در گروه‌های غیرعضو" value={hoursText(data.non_member_minutes)} />
      </Box>

      <Section title="ساعت من به تفکیک دوره" note="فقط دوره‌هایی که ساعت دارند" actions={<Toggle label="دورهٔ ساعت من" value={period} options={PERIODS} onChange={setPeriod} />}>
        {worked.length === 0 ? <Typography color="text.secondary">در این بازه ساعتی برای شما ثبت نشده است.</Typography> : (
          <SimpleTable label="ساعت من به تفکیک دوره" head={["دوره", "عضو", "غیرعضو", "مجموع"]}
            rows={worked.map((p) => ({ key: p.key, cells: [bucketLabel(p.key), hoursText(p.member_minutes), hoursText(p.non_member_minutes), hoursText(p.total_minutes)] }))} />
        )}
      </Section>

      {data.non_member.length > 0 && (
        <Section title="کار در گروه‌های غیرعضو">
          <SimpleTable label="کار در گروه‌های غیرعضو" head={["گروه", "تجهیز", "نوع گزارش", "ساعت"]}
            rows={data.non_member.map((r) => ({
              key: `${r.group_name}-${r.equipment_code}-${r.report_type}`,
              cells: [r.group_name, r.equipment_code ? <Ltr>{r.equipment_code}</Ltr> : "بدون تجهیز", r.report_type, hoursText(r.minutes)],
            }))} />
        </Section>
      )}

      <Section metric={catalog.my_reports} title="گزارش‌های ثبت‌شدهٔ من">
        <SimpleTable label="گزارش‌های ثبت‌شدهٔ من" head={[...KINDS.map(([, name]) => name), "مجموع"]}
          rows={[{ key: "mine", cells: [...KINDS.map(([k]) => faNumber(data.my_reports[k])), faNumber(data.my_reports.total)] }]} />
      </Section>
    </Stack>
  );
}
