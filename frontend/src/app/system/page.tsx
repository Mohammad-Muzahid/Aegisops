"use client";
// System observability: service health, request rate, errors, latency, database pool, memory; logs and slow traces.
import { useState } from "react";
import { Box, Button, Grid, Stack, Typography } from "@mui/material";
import LogIcon from "@mui/icons-material/SubjectOutlined";
import { useTool } from "@/hooks/useApi";
import { HBars, TimeChart, type Series } from "@/components/charts";
import { Empty, Fact, Loading, NotchButton, PageHeader, Panel, PillFilter, Problem, Section, StatusChip, pct, useToneColor, type Tone } from "@/components/ui";

interface Range { series: { labels: Record<string, string>; points: [number, number][] }[] }
const SERVICES = ["api-gateway", "payment-service", "user-service", "notification-service"];

function Chart({ title, promql, label, unit, format, floor }: { title: string; promql: string; label: string; unit?: string; format?: (v: number) => string; floor?: number }) {
  const { data, error, isLoading } = useTool<Range>("metrics_range", { promql, window: "30m", step_s: 30 }, { refreshInterval: 20000 });
  const s: Series[] = (data?.series ?? []).map((x) => ({ name: x.labels[label] ?? "value", points: x.points }));
  return (
    <Section eyebrow="Last 30 minutes" title={title}>
      {error ? <Problem error={error} /> : isLoading ? <Loading /> : s.length ? <TimeChart data={s} unit={unit} format={format} floor={floor} /> : <Empty text="No data in the last 30 minutes." />}
    </Section>
  );
}

interface Metrics { rps: number | null; error_rate: number | null; p95_ms: number | null }

function ServiceTile({ name, up, version, active, onPick }: { name: string; up: boolean; version: string; active: boolean; onPick: () => void }) {
  const { data: m } = useTool<Metrics>("service_metrics", { service: name, window: "5m" }, { refreshInterval: 15000 });
  const bad = (m?.error_rate ?? 0) >= 0.05 || (m?.p95_ms ?? 0) >= 1000;
  return (
    <Panel glow={active} actions={<NotchButton title={`Show the logs of ${name}`} onClick={onPick}><LogIcon fontSize="small" /></NotchButton>}
      eyebrow={`Version ${version}`} title={name}>
      <StatusChip label={!up ? "down" : bad ? "degraded" : "healthy"} tone={!up ? "critical" : bad ? "serious" : "good"} />
      <Stack direction="row" spacing={3} sx={{ mt: 2 }}>
        <Fact label="Req/s">{m?.rps?.toFixed(1) ?? "—"}</Fact>
        <Fact label="Errors">{pct(m?.error_rate)}</Fact>
        <Fact label="p95">{m?.p95_ms != null ? `${Math.round(m.p95_ms)} ms` : "—"}</Fact>
      </Stack>
    </Panel>
  );
}

const levelTone: Record<string, Tone> = { error: "critical", critical: "critical", fatal: "critical", warning: "warning", warn: "warning" };
const pctFmt = (v: number) => `${+(v * 100).toFixed(1)}%`;

function LogLine({ at, level, msg }: { at: string; level: string; msg: string }) {
  const color = useToneColor(levelTone[level.toLowerCase()] ?? "neutral");
  return (
    <Box sx={{ display: "grid", gridTemplateColumns: "84px 64px 1fr", gap: 1, py: 0.4 }}>
      <Box sx={{ color: "text.secondary" }}>{at}</Box><Box sx={{ color, fontWeight: 600 }}>{level}</Box><Box sx={{ overflowWrap: "anywhere" }}>{msg}</Box>
    </Box>
  );
}

export default function SystemPage() {
  const health = useTool<{ services: { name: string; up: boolean; version: string }[] }>("service_health", {}, { refreshInterval: 15000 });
  const [service, setService] = useState("payment-service");
  const logs = useTool<{ lines: { ts: number; level: string; msg: string }[]; counts: Record<string, number> }>("logs_search", { service, level: "warning", window: "15m", limit: 50 }, { refreshInterval: 15000 });
  const traces = useTool<{ traces: { trace_id: string; root: string; duration_ms: number }[] }>("traces_slowest", { service, window: "15m", limit: 5 }, { refreshInterval: 30000 });
  return (
    <>
      <PageHeader title="Systems" subtitle="Metrics, logs and traces of the services (Prometheus, Loki, Tempo)"
        action={<Button variant="outlined" href="http://127.0.0.1:3101/d/sim-company" target="_blank" rel="noreferrer">Open in Grafana</Button>} />
      <Problem error={health.error} />
      <Grid container spacing={2} sx={{ mb: 2 }}>
        {(health.data?.services ?? []).map((x) => <Grid key={x.name} size={{ xs: 12, sm: 6, lg: 3 }}><ServiceTile {...x} active={x.name === service} onPick={() => setService(x.name)} /></Grid>)}
      </Grid>
      <Grid container spacing={2}>
        <Grid size={{ xs: 12, lg: 6 }}><Chart title="Requests per second" promql="sum by (service) (rate(http_requests_total[1m]))" label="service" /></Grid>
        <Grid size={{ xs: 12, lg: 6 }}><Chart title="Error rate" promql='sum by (service) (rate(http_requests_total{status=~"5.."}[1m])) / sum by (service) (rate(http_requests_total[1m]))' label="service" format={pctFmt} floor={0.1} /></Grid>
        <Grid size={{ xs: 12, lg: 6 }}><Chart title="p95 latency (ms)" promql="1000 * histogram_quantile(0.95, sum by (service, le) (rate(http_request_duration_seconds_bucket[1m])))" label="service" unit=" ms" /></Grid>
        <Grid size={{ xs: 12, lg: 6 }}><Chart title="Database pool in use" promql="sim_db_pool_in_use / sim_db_pool_max" label="service" format={pctFmt} floor={0.1} /></Grid>
        <Grid size={{ xs: 12, lg: 6 }}><Chart title="Memory (MB)" promql='process_resident_memory_bytes{job="sim"} / 1048576' label="service" unit=" MB" /></Grid>
        <Grid size={{ xs: 12, lg: 6 }}><Chart title="Data volume used" promql="sim_disk_used_ratio" label="service" format={pctFmt} floor={0.1} /></Grid>
        <Grid size={12}>
          <Section eyebrow="Last 15 minutes" title="Logs and slow requests" action={
            <PillFilter label="Service" value={service} onChange={setService} options={SERVICES.map((v) => ({ value: v, label: v }))} />}>
            <Grid container spacing={3}>
              <Grid size={{ xs: 12, lg: 8 }}>
                <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
                  Warnings and errors: {Object.entries(logs.data?.counts ?? {}).map(([k, v]) => `${v} ${k}`).join(", ") || "none"}
                </Typography>
                <Box sx={{ maxHeight: 340, overflow: "auto", p: 1.5, borderRadius: "16px", border: 1, borderColor: "divider", bgcolor: "background.default", fontFamily: "ui-monospace, monospace", fontSize: 12 }}>
                  {logs.error ? <Problem error={logs.error} /> : !logs.data?.lines.length ? <Empty text="No warnings or errors." /> : logs.data.lines.map((l, i) => (
                    <LogLine key={i} at={new Date(l.ts / 1e6).toLocaleTimeString()} level={l.level} msg={l.msg} />
                  ))}
                </Box>
              </Grid>
              <Grid size={{ xs: 12, lg: 4 }}>
                <Typography variant="body2" color="text.secondary" sx={{ mb: 1.5 }}>Slowest requests (over 200 ms)</Typography>
                {!traces.data?.traces.length ? <Empty text="No slow requests." />
                  : <HBars data={[...traces.data.traces].sort((a, b) => b.duration_ms - a.duration_ms).map((tr, i) => ({ label: `${i + 1}. ${tr.root}`, value: tr.duration_ms, note: `Trace ${tr.trace_id}` }))} format={(v) => `${Math.round(v)} ms`} />}
              </Grid>
            </Grid>
          </Section>
        </Grid>
      </Grid>
    </>
  );
}
