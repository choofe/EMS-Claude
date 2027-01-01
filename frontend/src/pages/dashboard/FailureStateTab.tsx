import { useState } from "react";
import { Link as RouterLink } from "react-router-dom";
import { Box, Stack, Typography } from "@mui/material";
import { kpiApi, type KpiRange } from "../../api/resources";
import type { KpiPeriod } from "../../api/types";
import { ErrorAlert, Loading, Ltr } from "../../components/common";
import { formatJalaliDate, parseServerDate } from "../../lib/dates";
import { durationText } from "../../lib/episodes";
import { bucketLabel, faNumber, hoursText, percentText } from "../../lib/kpi";
import { BarList, Figure, Section, SimpleTable, Toggle, type Catalog } from "./parts";
import { useRangeLoad } from "./useRangeLoad";

const PERIODS: [KpiPeriod, string][] = [["day", "روزانه"], ["month", "ماهانه"], ["year", "سالانه"]];

export function FailureStateTab({ range, catalog }: { range: KpiRange; catalog: Catalog }) {
  const [period, setPeriod] = useState<KpiPeriod>("month");
  const { data, error } = useRangeLoad(range, () => kpiApi.failureState({ ...range, period }), [period]);
  if (error) return <ErrorAlert error={error} />;
  if (!data) return <Loading />;

  const { failures, stop_to_restore: restore, open_stops: open, reliability: rel } = data;
  const closedSample = `از ${faNumber(restore.count)} توقف بسته`;
  const relSample = `${faNumber(rel.equipment_count)} تجهیز فعال · ${faNumber(rel.failures)} خرابی` +
    (rel.operating_minutes ? ` · تا پایان ${formatJalaliDate(new Date(parseServerDate(rel.until).getTime() - 1))}` : "");
  return (
    <Stack gap={2}>
      <Box sx={{ display: "grid", gap: 1.5, gridTemplateColumns: { xs: "1fr", sm: "1fr 1fr", lg: "repeat(3, 1fr)" } }}>
        <Figure metric={catalog.failures} title="تعداد خرابی" value={faNumber(failures.total)} />
        <Figure metric={catalog.stop_to_restore} title="میانگین توقف تا رفع" value={hoursText(restore.mean_minutes)} sample={`${closedSample} · ساعت کاری`} />
        <Figure metric={catalog.stop_to_restore} title="میانهٔ توقف تا رفع" value={hoursText(restore.median_minutes)} sample={`${closedSample} · ساعت کاری`} />
        <Figure metric={catalog.open_stops} title="توقف‌های باز" value={faNumber(open.count)}
          sample={<>
            وضعیت همین لحظه، مستقل از بازه
            {open.oldest && <><br />قدیمی‌ترین: <RouterLink to={`/episodes/${open.oldest.episode_id}`}><Ltr>{open.oldest.equipment.code}</Ltr></RouterLink>
              {` · ${durationText(open.oldest.age_minutes, 1440)} از شروع · ${hoursText(open.oldest.downtime_minutes)} کاری`}</>}
          </>} />
        <Figure metric={catalog.availability} title="دسترس‌پذیری" value={percentText(rel.availability, rel.downtime_minutes > 0)} sample={relSample} />
        <Figure metric={catalog.mtbf} title="فاصلهٔ بین خرابی‌ها (MTBF)" value={hoursText(rel.mtbf_minutes)} sample={relSample} />
      </Box>

      <Section metric={catalog.failures} title="تعداد خرابی" actions={<Toggle label="دورهٔ تعداد خرابی" value={period} options={PERIODS} onChange={setPeriod} />}>
        <BarList empty="در این بازه دوره‌ای نیست." bars={failures.series.map((p) => ({ key: p.key, label: bucketLabel(p.key), value: p.count, text: faNumber(p.count) }))} />
      </Section>

      <Section metric={catalog.stop_to_restore} title="توقف تا رفع" note="ماهانه، بر حسب ساعت کاری">
        <SimpleTable label="توقف تا رفع ماهانه" head={["ماه", "توقف بسته", "میانگین", "میانه"]}
          rows={restore.monthly.map((m) => ({ key: m.key, cells: [bucketLabel(m.key), faNumber(m.count), hoursText(m.mean_minutes), hoursText(m.median_minutes)] }))} />
      </Section>

      <Section title="دسترس‌پذیری و MTBF ماهانه" metric={catalog.availability && { ...catalog.availability, title_fa: "دسترس‌پذیری و MTBF ماهانه" }}>
        <SimpleTable label="دسترس‌پذیری و MTBF ماهانه" head={["ماه", "دسترس‌پذیری", "MTBF", "توقف کاری", "خرابی"]}
          rows={rel.monthly.map((m) => ({ key: m.key, cells: [bucketLabel(m.key), percentText(m.availability, m.downtime_minutes > 0), hoursText(m.mtbf_minutes),
            m.operating_minutes ? hoursText(m.downtime_minutes) : "—", faNumber(m.failures)] }))} />
        <Typography variant="caption" color="text.secondary">دو شاخص بالا فقط تجهیزات فعال و تا پایان دیروز را در بر می‌گیرند.</Typography>
      </Section>
    </Stack>
  );
}
