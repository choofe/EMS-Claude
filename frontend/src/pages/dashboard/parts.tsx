import type { ReactNode } from "react";
import { Box, Chip, Paper, Stack, Table, TableBody, TableCell, TableContainer, TableHead, TableRow, ToggleButton, ToggleButtonGroup, Typography } from "@mui/material";
import type { KpiMetric, KpiPeriod } from "../../api/types";
import { HelpHint } from "../../components/HelpHint";

export type Catalog = Record<string, KpiMetric>;

export const PERIODS: [KpiPeriod, string][] = [["day", "روزانه"], ["month", "ماهانه"], ["year", "سالانه"]];

/** Title of one metric with its help (definition, formula, date basis) and the «آزمایشی» mark, both from the server. */
export function MetricTitle({ metric, title, component = "h2" }: { metric?: KpiMetric; title: string; component?: "h2" | "p" }) {
  const name = metric?.title_fa ?? title;
  return (
    <Stack direction="row" alignItems="center" flexWrap="wrap" gap={0.5}>
      <Typography component={component} variant="subtitle1" fontWeight={700}>{name}</Typography>
      {metric?.provisional && <Chip size="small" color="warning" variant="outlined" label="آزمایشی" />}
      {metric && (
        <HelpHint label={`راهنمای ${name}`}>
          <p>{metric.formula_fa}</p>
          <p>مبنای تاریخ: {metric.date_basis_fa}</p>
        </HelpHint>
      )}
    </Stack>
  );
}

export function Section({ metric, title, actions, note, children }: { metric?: KpiMetric; title: string; actions?: ReactNode; note?: ReactNode; children: ReactNode }) {
  return (
    <Paper variant="outlined" sx={{ p: 1.5, minWidth: 0 }} component="section" aria-label={metric?.title_fa ?? title}>
      <Stack direction="row" alignItems="center" justifyContent="space-between" flexWrap="wrap" gap={1} sx={{ mb: 1 }}>
        <MetricTitle metric={metric} title={title} />
        {actions}
      </Stack>
      {note && <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>{note}</Typography>}
      {children}
    </Paper>
  );
}

/** One headline figure; `sample` says what it was computed from. */
export function Figure({ metric, title, value, sample }: { metric?: KpiMetric; title: string; value: string; sample?: ReactNode }) {
  return (
    <Paper variant="outlined" sx={{ p: 1.5 }} role="group" aria-label={title}>
      <MetricTitle metric={metric && { ...metric, title_fa: title }} title={title} component="p" />
      <Typography variant="h5" component="p" sx={{ my: 0.5 }}>{value}</Typography>
      {sample && <Typography variant="caption" color="text.secondary">{sample}</Typography>}
    </Paper>
  );
}

export interface Bar { key: string; label: ReactNode; value: number; text: string }

/** Horizontal bars in plain CSS (no chart library). The number is always written: the bar is only a visual aid. */
export function BarList({ bars, empty, full }: { bars: Bar[]; empty: string; full?: number }) {
  if (bars.length === 0) return <Typography color="text.secondary">{empty}</Typography>;
  const max = full ?? (Math.max(0, ...bars.map((b) => b.value)) || 1);
  return (
    <Box component="ul" sx={{ listStyle: "none", m: 0, p: 0, maxHeight: 360, overflowY: "auto" }}>
      {bars.map((b) => (
        <Box component="li" key={b.key} sx={{ display: "grid", gridTemplateColumns: "minmax(80px, 35%) 1fr auto", alignItems: "center", gap: 1, py: 0.25 }}>
          <Typography variant="body2" component="span" sx={{ overflowWrap: "anywhere" }}>{b.label}</Typography>
          <Box aria-hidden sx={{ height: 12 }}><Box sx={{ height: "100%", width: `${(b.value / max) * 100}%`, bgcolor: "primary.main", borderRadius: 0.5 }} /></Box>
          <Typography variant="body2" component="span" sx={{ minWidth: 24, textAlign: "end" }}>{b.text}</Typography>
        </Box>
      ))}
    </Box>
  );
}

export function SimpleTable({ label, head, rows }: { label: string; head: string[]; rows: { key: string | number; cells: ReactNode[] }[] }) {
  return (
    <TableContainer sx={{ maxHeight: 360 }}>
      <Table size="small" stickyHeader aria-label={label}>
        <TableHead><TableRow>{head.map((h) => <TableCell key={h}>{h}</TableCell>)}</TableRow></TableHead>
        <TableBody>
          {rows.map((r) => <TableRow key={r.key}>{r.cells.map((c, i) => <TableCell key={head[i]}>{c}</TableCell>)}</TableRow>)}
        </TableBody>
      </Table>
    </TableContainer>
  );
}

export function Toggle<T extends string | number>({ label, value, options, onChange }: { label: string; value: T; options: [T, string][]; onChange: (v: T) => void }) {
  return (
    <ToggleButtonGroup size="small" exclusive value={value} aria-label={label} onChange={(_, v) => { if (v !== null) onChange(v as T); }}>
      {options.map(([v, text]) => <ToggleButton key={v} value={v}>{text}</ToggleButton>)}
    </ToggleButtonGroup>
  );
}
