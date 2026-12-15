"use client";
// Performance: load-test results (Locust) and live latency of the API, agents and tools.
import { Box, Grid, Stack, Table, TableBody, TableCell, TableHead, TableRow, Typography } from "@mui/material";
import { useApi, useTool } from "@/hooks/useApi";
import { HBars, TimeChart, type Series } from "@/components/charts";
import { Empty, Loading, PageHeader, Panel, Problem, Section, StatusChip, when } from "@/components/ui";

interface LoadTest { run_at: string; users: number; duration_s: number; endpoints: { name: string; requests: number; rps: number; p50_ms: number; p95_ms: number; p99_ms: number; error_rate: number }[];
  totals: { requests: number; rps: number; p50_ms: number; p95_ms: number; p99_ms: number; error_rate: number }; resources?: Record<string, number | null> }
interface Range { series: { labels: Record<string, string>; points: [number, number][] }[] }

function Live({ title, promql, label, unit }: { title: string; promql: string; label: string; unit?: string }) {
  const { data, error, isLoading } = useTool<Range>("metrics_range", { promql, window: "1h", step_s: 60 }, { refreshInterval: 30000 });
  const s: Series[] = (data?.series ?? []).map((x) => ({ name: x.labels[label] ?? label, points: x.points }));
  return <Section eyebrow="Live · last hour" title={title}>{error ? <Problem error={error} /> : isLoading ? <Loading /> : s.length ? <TimeChart data={s} unit={unit} /> : <Empty text="No samples yet." />}</Section>;
}

export default function Performance() {
  const lt = useApi<LoadTest | null>("/performance/load-test", { refreshInterval: 0 });
  const t = lt.data?.totals;
  return (
    <>
      <PageHeader title="Performance" subtitle="How fast AegisOps itself is: the latest load test (make load-test) and live measurements" />
      <Problem error={lt.error} />
      {t && (
        <Grid container spacing={2} sx={{ mb: 2 }}>
          <Grid size={{ xs: 12, md: 5 }}>
            <Panel glow eyebrow={`Load test: ${lt.data!.users} users for ${lt.data!.duration_s} s`} title="Requests handled per second">
              <Typography sx={{ fontSize: 56, fontWeight: 650, letterSpacing: -2, lineHeight: 1 }}>{t.rps.toFixed(0)}<Typography component="span" sx={{ fontSize: 18, color: "text.secondary", ml: 0.75 }}>req/s</Typography></Typography>
              <Stack direction="row" spacing={2} sx={{ mt: 2, alignItems: "center", flexWrap: "wrap", rowGap: 1 }}>
                <StatusChip label={`${(t.error_rate * 100).toFixed(2)}% errors`} tone={t.error_rate > 0.01 ? "serious" : "good"} />
                <Typography variant="body2" color="text.secondary">{t.requests.toLocaleString()} requests in total</Typography>
              </Stack>
            </Panel>
          </Grid>
          <Grid size={{ xs: 12, md: 7 }}>
            <Panel eyebrow="Same test" title="How long people waited">
              <HBars data={[{ label: "Half of the requests were faster than", value: t.p50_ms }, { label: "95 of 100 were faster than", value: t.p95_ms }, { label: "99 of 100 were faster than", value: t.p99_ms }]} format={(v) => `${Math.round(v)} ms`} />
            </Panel>
          </Grid>
        </Grid>
      )}
      <Grid container spacing={2}>
        <Grid size={12}>
          <Section eyebrow={lt.data ? when(lt.data.run_at) : undefined} title="Latest load test, by endpoint">
            {lt.isLoading ? <Loading /> : !lt.data ? <Empty text="No load test yet. Run make load-test." /> : (
              <Box sx={{ overflowX: "auto" }}>
                <Table size="small">
                  <TableHead><TableRow><TableCell>Endpoint</TableCell><TableCell align="right">Requests</TableCell><TableCell align="right">Req/s</TableCell>
                    <TableCell align="right">p50</TableCell><TableCell align="right">p95</TableCell><TableCell align="right">p99</TableCell><TableCell align="right">Errors</TableCell></TableRow></TableHead>
                  <TableBody>{lt.data.endpoints.map((e) => (
                    <TableRow key={e.name} hover><TableCell sx={{ fontWeight: 500 }}>{e.name}</TableCell><TableCell align="right">{e.requests}</TableCell><TableCell align="right">{e.rps.toFixed(1)}</TableCell>
                      <TableCell align="right">{e.p50_ms} ms</TableCell><TableCell align="right">{e.p95_ms} ms</TableCell><TableCell align="right">{e.p99_ms} ms</TableCell>
                      <TableCell align="right">{(e.error_rate * 100).toFixed(2)}%</TableCell></TableRow>))}
                  </TableBody>
                </Table>
                {lt.data.resources && <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>During the test: {Object.entries(lt.data.resources).map(([k, v]) => `${k} ${v ?? "—"}`).join(" · ")}</Typography>}
              </Box>
            )}
          </Section>
        </Grid>
        <Grid size={{ xs: 12, lg: 6 }}><Live title="API latency p50 / p95 / p99 (s)" promql='label_replace(histogram_quantile(0.5, sum by (le) (rate(aegisops_http_request_seconds_bucket[5m]))), "q", "p50", "", "") or label_replace(histogram_quantile(0.95, sum by (le) (rate(aegisops_http_request_seconds_bucket[5m]))), "q", "p95", "", "") or label_replace(histogram_quantile(0.99, sum by (le) (rate(aegisops_http_request_seconds_bucket[5m]))), "q", "p99", "", "")' label="q" unit=" s" /></Grid>
        <Grid size={{ xs: 12, lg: 6 }}><Live title="API requests per second" promql="sum(rate(aegisops_http_request_seconds_count[5m]))" label="rps" /></Grid>
        <Grid size={{ xs: 12, lg: 6 }}><Live title="Agent step p95 (s)" promql="histogram_quantile(0.95, sum by (agent, le) (rate(aegisops_agent_seconds_bucket[30m])))" label="agent" unit=" s" /></Grid>
        <Grid size={{ xs: 12, lg: 6 }}><Live title="Tool call p95 (s)" promql="histogram_quantile(0.95, sum by (tool, le) (rate(aegisops_tool_seconds_bucket[30m])))" label="tool" unit=" s" /></Grid>
        <Grid size={{ xs: 12, lg: 6 }}><Live title="Model call p95 (s)" promql="histogram_quantile(0.95, sum by (model, le) (rate(aegisops_llm_seconds_bucket[30m])))" label="model" unit=" s" /></Grid>
        <Grid size={{ xs: 12, lg: 6 }}><Live title="Process memory (MB)" promql='process_resident_memory_bytes{job="aegisops"} / 1048576' label="service" unit=" MB" /></Grid>
      </Grid>
    </>
  );
}
