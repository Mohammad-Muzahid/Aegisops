"use client";
// System observability: service health, request rate, errors, latency, database pool, memory; logs and slow traces.
import { useState } from "react";
import { Box, Button, Grid, MenuItem, Stack, TextField, Typography } from "@mui/material";
import { useTool } from "@/hooks/useApi";
import { TimeChart, type Series } from "@/components/charts";
import { Empty, Loading, PageHeader, Problem, Section, StatusChip } from "@/components/ui";

interface Range { series: { labels: Record<string, string>; points: [number, number][] }[] }
const SERVICES = ["api-gateway", "payment-service", "user-service", "notification-service"];

function Chart({ title, promql, label, unit, format }: { title: string; promql: string; label: string; unit?: string; format?: (v: number) => string }) {
  const { data, error, isLoading } = useTool<Range>("metrics_range", { promql, window: "30m", step_s: 30 }, { refreshInterval: 20000 });
  const s: Series[] = (data?.series ?? []).map((x) => ({ name: x.labels[label] ?? "value", points: x.points }));
  return (
    <Section title={title}>
      {error ? <Problem error={error} /> : isLoading ? <Loading /> : s.length ? <TimeChart data={s} unit={unit} format={format} /> : <Empty text="No data in the last 30 minutes." />}
    </Section>
  );
}

const pctFmt = (v: number) => `${(v * 100).toFixed(0)}%`;

export default function SystemPage() {
  const health = useTool<{ services: { name: string; up: boolean; version: string }[] }>("service_health", {}, { refreshInterval: 15000 });
  const [service, setService] = useState("payment-service");
  const logs = useTool<{ lines: { ts: number; level: string; msg: string }[]; counts: Record<string, number> }>("logs_search", { service, level: "warning", window: "15m", limit: 50 }, { refreshInterval: 15000 });
  const traces = useTool<{ traces: { trace_id: string; root: string; duration_ms: number }[] }>("traces_slowest", { service, window: "15m", limit: 5 }, { refreshInterval: 30000 });
  return (
    <>
      <PageHeader title="System observability" subtitle="Metrics, logs and traces of the services (Prometheus, Loki, Tempo)"
        action={<Button variant="outlined" href="http://127.0.0.1:3101/d/sim-company" target="_blank" rel="noreferrer">Open in Grafana</Button>} />
      <Stack direction="row" spacing={1} sx={{ mb: 2, flexWrap: "wrap", gap: 1 }}>
        {(health.data?.services ?? []).map((s) => <StatusChip key={s.name} label={`${s.name} ${s.version}`} tone={s.up ? "good" : "critical"} />)}
      </Stack>
      <Grid container spacing={2}>
        <Grid size={{ xs: 12, lg: 6 }}><Chart title="Requests per second" promql="sum by (service) (rate(http_requests_total[1m]))" label="service" /></Grid>
        <Grid size={{ xs: 12, lg: 6 }}><Chart title="Error rate" promql='sum by (service) (rate(http_requests_total{status=~"5.."}[1m])) / sum by (service) (rate(http_requests_total[1m]))' label="service" format={pctFmt} /></Grid>
        <Grid size={{ xs: 12, lg: 6 }}><Chart title="p95 latency (ms)" promql="1000 * histogram_quantile(0.95, sum by (service, le) (rate(http_request_duration_seconds_bucket[1m])))" label="service" unit=" ms" /></Grid>
        <Grid size={{ xs: 12, lg: 6 }}><Chart title="Database pool in use" promql="sim_db_pool_in_use / sim_db_pool_max" label="service" format={pctFmt} /></Grid>
        <Grid size={{ xs: 12, lg: 6 }}><Chart title="Memory (MB)" promql='process_resident_memory_bytes{job="sim"} / 1048576' label="service" unit=" MB" /></Grid>
        <Grid size={{ xs: 12, lg: 6 }}><Chart title="Data volume used" promql="sim_disk_used_ratio" label="service" format={pctFmt} /></Grid>
        <Grid size={12}>
          <Section title="Logs and slow traces" action={
            <TextField select size="small" value={service} onChange={(e) => setService(e.target.value)} sx={{ minWidth: 200 }}>
              {SERVICES.map((s) => <MenuItem key={s} value={s}>{s}</MenuItem>)}
            </TextField>}>
            <Grid container spacing={2}>
              <Grid size={{ xs: 12, lg: 8 }}>
                <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>Warnings and errors, last 15 minutes: {JSON.stringify(logs.data?.counts ?? {})}</Typography>
                <Box sx={{ maxHeight: 320, overflow: "auto", fontFamily: "monospace", fontSize: 12 }}>
                  {logs.error ? <Problem error={logs.error} /> : !logs.data?.lines.length ? <Empty text="No warnings or errors." /> : logs.data.lines.map((l, i) => (
                    <div key={i}><span style={{ opacity: 0.6 }}>{new Date(l.ts / 1e6).toLocaleTimeString()}</span> <b>{l.level}</b> {l.msg}</div>
                  ))}
                </Box>
              </Grid>
              <Grid size={{ xs: 12, lg: 4 }}>
                <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>Slowest traces (over 200 ms)</Typography>
                {!traces.data?.traces.length ? <Empty text="No slow traces." /> : traces.data.traces.map((tr) => (
                  <Typography key={tr.trace_id} variant="body2">{tr.duration_ms} ms · {tr.root}</Typography>
                ))}
              </Grid>
            </Grid>
          </Section>
        </Grid>
      </Grid>
    </>
  );
}
