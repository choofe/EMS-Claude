import { useState } from "react";
import { Link as RouterLink } from "react-router-dom";
import { Box, Stack, Typography } from "@mui/material";
import { kpiApi, type KpiRange } from "../../api/resources";
import type { Group, KpiCause } from "../../api/types";
import { ErrorAlert, Loading, Ltr } from "../../components/common";
import { formatJalaliDateTime } from "../../lib/dates";
import { bucketLabel, faNumber, percentText } from "../../lib/kpi";
import { BarList, Figure, Section, SimpleTable, Toggle, type Catalog } from "./parts";
import { useRangeLoad } from "./useRangeLoad";

/** Two groups may each have a cause of one name: only then is the owner written beside it. */
function causeLabel(cause: KpiCause, all: KpiCause[], groups: Group[]): string {
  if (cause.kind === "OTHER") return "سایر";
  if (cause.kind === "NONE") return "بدون عامل ثبت‌شده";
  const name = cause.name ?? "—";
  if (all.filter((c) => c.name === cause.name && c.kind === "ITEM").length < 2) return name;
  const owner = cause.group_id === null ? "مشترک" : groups.find((g) => g.id === cause.group_id)?.name;
  return owner ? `${name} (${owner})` : name;
}

export function FailureAnalysisTab({ range, catalog, groups }: { range: KpiRange; catalog: Catalog; groups: Group[] }) {
  const [top, setTop] = useState(5);
  const [topStop, setTopStop] = useState(3);
  const { data, error } = useRangeLoad(range, () => kpiApi.failureAnalysis({ ...range, top, top_stop: topStop }), [top, topStop]);
  if (error) return <ErrorAlert error={error} />;
  if (!data) return <Loading />;

  const { sessions } = data;
  const sample = `از ${faNumber(sessions.closed_stops)} توقف بسته`;
  const singleSample = `${faNumber(sessions.single_session_stops)} ${sample}`;
  return (
    <Stack gap={2}>
      <Box sx={{ display: "grid", gap: 1.5, gridTemplateColumns: { xs: "1fr", sm: "1fr 1fr" } }}>
        <Figure metric={catalog.sessions_per_stop} title="میانگین نشست تا راه‌اندازی" value={faNumber(sessions.mean_sessions)} sample={sample} />
        <Figure metric={catalog.single_session_share} title="رفع در یک نشست" value={percentText(sessions.single_session_share)} sample={singleSample} />
      </Box>
      <Box sx={{ display: "grid", gap: 2, gridTemplateColumns: { xs: "minmax(0, 1fr)", lg: "1fr 1fr" } }}>
        <Section metric={catalog.top_equipment} title="تجهیزات پرخرابی" actions={<Toggle label="تعداد تجهیزات" value={top} options={[[5, "۵"], [10, "۱۰"]]} onChange={setTop} />}>
          <BarList empty="در این بازه توقفی شروع نشده است." bars={data.top_equipment.map((t) => ({
            key: String(t.equipment.id), value: t.stops, text: faNumber(t.stops),
            label: <RouterLink to={`/equipment/${t.equipment.id}`}><Ltr>{t.equipment.code}</Ltr></RouterLink>,
          }))} />
        </Section>
        <Section metric={catalog.causes} title="فراوانی علت">
          <BarList empty="در این بازه توقفی شروع نشده است." bars={data.causes.map((c) => ({
            key: `${c.kind}-${c.item_id ?? ""}`, value: c.stops, text: faNumber(c.stops), label: causeLabel(c, data.causes, groups),
          }))} />
        </Section>
      </Box>
      <Section title="نشست‌ها به تفکیک ماه" metric={catalog.sessions_per_stop && { ...catalog.sessions_per_stop, title_fa: "نشست‌ها به تفکیک ماه" }}>
        <SimpleTable label="نشست‌ها به تفکیک ماه" head={["ماه", "توقف بسته", "میانگین نشست", "رفع در یک نشست"]}
          rows={sessions.monthly.map((m) => ({ key: m.key, cells: [bucketLabel(m.key), faNumber(m.closed_stops), faNumber(m.mean_sessions), percentText(m.single_session_share)] }))} />
      </Section>
      <Section metric={catalog.top_stops} title="توقف‌های پرتعمیر" actions={<Toggle label="تعداد توقف‌ها" value={topStop} options={[[3, "۳"], [5, "۵"]]} onChange={setTopStop} />}>
        {data.top_stops.length === 0 ? <Typography color="text.secondary">توقفِ دارای نشست در این بازه نیست.</Typography> : (
          <SimpleTable label="توقف‌های پرتعمیر" head={["تجهیز", "شروع", "پایان", "نشست", "جزئیات"]}
            rows={data.top_stops.map((s) => ({ key: s.episode_id, cells: [<Ltr>{s.equipment.code}</Ltr>, formatJalaliDateTime(s.started_at),
              s.ended_at ? formatJalaliDateTime(s.ended_at) : "باز", faNumber(s.sessions), <RouterLink to={`/episodes/${s.episode_id}`}>مشاهده</RouterLink>] }))} />
        )}
      </Section>
    </Stack>
  );
}
