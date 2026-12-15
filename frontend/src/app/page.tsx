"use client";
// Command Centre: live traffic, latency, incidents this week, approvals, AI confidence, resolution rate,
// service health, latest root cause, agent and tool activity, deployments.
import Link from "next/link";
import { Box, Button, Chip, Grid, Link as MuiLink, Stack, Table, TableBody, TableCell, TableHead, TableRow, Typography, alpha, useTheme } from "@mui/material";
import DownloadIcon from "@mui/icons-material/FileDownloadOutlined";
import ArrowIcon from "@mui/icons-material/ArrowOutward";
import BellIcon from "@mui/icons-material/NotificationsNoneOutlined";
import ChartIcon from "@mui/icons-material/InsightsOutlined";
import BoltIcon from "@mui/icons-material/AutoAwesomeOutlined";
import { useApi, useTool } from "@/hooks/useApi";
import { Delta, Empty, Loading, NotchButton, PageHeader, Panel, Problem, StatusChip, pct, severityTone, statusTone, when } from "@/components/ui";
import { PillBars, Ring, Sparkline } from "@/components/charts";
import Orb from "@/components/Orb";
import type { AuditEntry, Automation, Incident, Investigation, Page, Summary } from "@/types/api";

interface Health { services: { name: string; up: boolean; version: string }[] }
interface Metrics { service: string; rps: number | null; error_rate: number | null; p95_ms: number | null }
interface Deployments { deployments: { service: string; version: string; at: string; status: string; changes: Record<string, unknown> }[] }
interface Range { series: { labels: Record<string, string>; points: [number, number][] }[] }

const DAY = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

function useSeries(promql: string) {
  const r = useTool<Range>("metrics_range", { promql, window: "30m", step_s: 30 }, { refreshInterval: 20000 });
  const pts = (r.data?.series?.[0]?.points ?? []).filter(([, v]) => Number.isFinite(v));
  return { ...r, pts, last: pts.at(-1)?.[1] ?? null, first: pts[0]?.[1] ?? null };
}

function change(first: number | null, last: number | null) {
  if (first == null || last == null || first === 0) return null;
  return (last - first) / first;
}

function ServiceRow({ name, up, version }: { name: string; up: boolean; version: string }) {
  const { data: m } = useTool<Metrics>("service_metrics", { service: name, window: "5m" }, { refreshInterval: 15000 });
  const bad = !up || (m?.error_rate ?? 0) >= 0.05 || (m?.p95_ms ?? 0) >= 1000;
  return (
    <TableRow hover>
      <TableCell sx={{ fontWeight: 500 }}>{name}</TableCell>
      <TableCell><StatusChip label={!up ? "down" : bad ? "degraded" : "healthy"} tone={!up ? "critical" : bad ? "serious" : "good"} /></TableCell>
      <TableCell align="right">{m?.rps?.toFixed(1) ?? "—"}</TableCell>
      <TableCell align="right">{pct(m?.error_rate)}</TableCell>
      <TableCell align="right">{m?.p95_ms != null ? `${m.p95_ms} ms` : "—"}</TableCell>
      <TableCell sx={{ display: { xs: "none", md: "table-cell" }, color: "text.secondary" }}>{version}</TableCell>
    </TableRow>
  );
}

function exportCsv(rows: Incident[]) {
  const cols: (keyof Incident)[] = ["id", "title", "severity", "status", "root_cause", "confidence", "created_at", "resolved_at"];
  const esc = (v: unknown) => `"${String(v ?? "").replaceAll('"', '""')}"`;
  const csv = [cols.join(","), ...rows.map((r) => cols.map((c) => esc(r[c])).join(","))].join("\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
  a.download = `aegisops-incidents-${new Date().toISOString().slice(0, 10)}.csv`;
  a.click();
  URL.revokeObjectURL(a.href);
}

export default function CommandCentre() {
  const t = useTheme();
  const summary = useApi<Summary>("/dashboard/summary");
  const incidents = useApi<Page<Incident>>("/incidents?limit=200");
  const health = useTool<Health>("service_health", {}, { refreshInterval: 15000 });
  const deploys = useTool<Deployments>("deployments_recent", { limit: 5 }, { refreshInterval: 30000 });
  const audit = useApi<Page<AuditEntry>>("/audit?limit=80");
  const auto = useApi<Automation>("/automation", { refreshInterval: 15000 });
  const traffic = useSeries("sum(rate(http_requests_total[1m]))");
  const errors = useSeries('sum(rate(http_requests_total{status=~"5.."}[1m])) / sum(rate(http_requests_total[1m]))');
  const latency = useSeries("1000 * histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket[1m])))");
  const latest = summary.data?.recent.find((i) => i.root_cause);
  const inv = useApi<Investigation>(summary.data?.recent[0] ? `/incidents/${summary.data.recent[0].id}/investigation` : null);
  const services = health.data?.services ?? [];
  const up = services.filter((s) => s.up).length;
  const toolCalls = (audit.data?.items ?? []).filter((a) => a.action === "tool.call").slice(0, 6);
  const agentRuns = (audit.data?.items ?? []).filter((a) => a.actor_kind === "agent").length;
  const all = incidents.data?.items ?? [];
  const pending = summary.data?.approvals_pending ?? 0;

  // incidents opened per day, last 7 days ending today
  const today = new Date(); today.setHours(0, 0, 0, 0);
  const week = Array.from({ length: 7 }, (_, i) => {
    const d = new Date(today); d.setDate(d.getDate() - (6 - i));
    const next = new Date(d); next.setDate(d.getDate() + 1);
    return { label: DAY[d.getDay()], value: all.filter((x) => { const c = new Date(x.created_at); return c >= d && c < next; }).length };
  });
  const weekTotal = week.reduce((a, b) => a + b.value, 0);
  const byStatus = summary.data?.by_status ?? {};
  const total = summary.data?.incidents_total ?? 0;
  const resolved = byStatus.resolved ?? 0;
  const trafficChange = change(traffic.first, traffic.last);
  const latencyChange = change(latency.first, latency.last);
  const stages = [
    { key: "investigating", label: "Investigating", n: (byStatus.open ?? 0) + (byStatus.investigating ?? 0) },
    { key: "awaiting_approval", label: "Awaiting approval", n: byStatus.awaiting_approval ?? 0 },
    { key: "executing", label: "Fixing / checking", n: (byStatus.executing ?? 0) + (byStatus.validating ?? 0) },
  ];
  const active = summary.data?.incidents_active ?? 0;

  return (
    <>
      <PageHeader title="Command Centre" crumb="Dashboard" subtitle="Live view of services, incidents and the AI agents"
        action={
          <Stack direction="row" spacing={1} sx={{ alignItems: "center", flexWrap: "wrap", rowGap: 1 }}>
            {auto.data && (
              <Chip size="small" variant="outlined" clickable component={Link} href="/automation" sx={{ borderColor: auto.data.enabled ? "primary.main" : "divider" }}
                label={auto.data.enabled ? `Automatic checks: every ${auto.data.every} ${auto.data.every === 1 ? auto.data.unit.slice(0, -1) : auto.data.unit}` : "Automatic checks: off"} />
            )}
            <Chip size="small" variant="outlined" sx={{ borderColor: "divider", pl: 0.5 }}
              icon={<Box component="span" sx={{ width: 8, height: 8, borderRadius: "50%", bgcolor: "primary.main", boxShadow: `0 0 0 4px ${alpha(t.palette.primary.main, 0.18)}` }} />}
              label="Live · refreshes every 15 s" />
            <Button variant="outlined" startIcon={<DownloadIcon />} disabled={!all.length} onClick={() => exportCsv(all)} sx={{ borderColor: "divider", color: "text.primary" }}>
              Export
            </Button>
          </Stack>
        } />
      <Problem error={summary.error ?? health.error} />

      <Grid container spacing={2} sx={{ mb: 2 }}>
        <Grid size={{ xs: 12, lg: 6 }}>
          <Panel glow eyebrow="Simulated company · last 30 minutes" title="Live traffic"
            actions={<><NotchButton title="System observability" href="/system"><ChartIcon fontSize="small" /></NotchButton>
              <NotchButton title="Open incidents" href="/incidents"><ArrowIcon fontSize="small" /></NotchButton></>}
            sx={{ minHeight: 252 }}>
            <Box sx={{ position: "relative" }}>
              <Orb />
              <Stack direction="row" spacing={4} sx={{ alignItems: "flex-end", position: "relative", flexWrap: "wrap" }}>
                <Box>
                  <Typography sx={{ fontSize: { xs: 44, md: 56 }, fontWeight: 650, letterSpacing: -2, lineHeight: 1 }}>
                    {traffic.last != null ? traffic.last.toFixed(1) : "—"}<Typography component="span" sx={{ fontSize: 18, color: "text.secondary", ml: 0.75, letterSpacing: 0 }}>req/s</Typography>
                  </Typography>
                </Box>
                <Stack direction="row" spacing={3} sx={{ pb: 0.75 }}>
                  <Box><Typography variant="caption" color="text.secondary">Services up</Typography><Typography sx={{ fontWeight: 600 }}>{health.data ? `${up}/${services.length}` : "—"}</Typography></Box>
                  <Box><Typography variant="caption" color="text.secondary">Error rate</Typography><Typography sx={{ fontWeight: 600 }}>{errors.last != null ? pct(errors.last, 2) : traffic.last != null ? "0.00%" : "—"}</Typography></Box>
                </Stack>
              </Stack>
              <Box sx={{ mt: 1.25 }}>{trafficChange != null ? <Delta text={`${Math.abs(trafficChange * 100).toFixed(1)}%`} good={trafficChange >= 0} up={trafficChange >= 0} note="vs 30 min ago" /> : <Typography variant="body2" color="text.secondary">Waiting for metrics…</Typography>}</Box>
              <Box sx={{ mt: 1, mr: { md: 28 } }}><Sparkline points={traffic.pts} height={72} format={(v) => `${v.toFixed(1)} req/s`} /></Box>
            </Box>
          </Panel>
        </Grid>
        <Grid size={{ xs: 12, sm: 6, lg: 3 }}>
          <Panel eyebrow="All services · p95" title="Response time"
            actions={<NotchButton title="Performance" href="/performance"><ArrowIcon fontSize="small" /></NotchButton>}>
            <Typography sx={{ fontSize: 36, fontWeight: 650, letterSpacing: -1, lineHeight: 1.1 }}>
              {latency.last != null ? Math.round(latency.last) : "—"}<Typography component="span" sx={{ fontSize: 15, color: "text.secondary", ml: 0.5 }}>ms</Typography>
            </Typography>
            <Box sx={{ mt: 0.75 }}>{latencyChange != null && <Delta text={`${Math.abs(latencyChange * 100).toFixed(1)}%`} good={latencyChange <= 0} up={latencyChange > 0} note="vs 30 min ago" />}</Box>
            <Box sx={{ mt: 2 }}><Sparkline points={latency.pts} height={92} format={(v) => `${Math.round(v)} ms`} /></Box>
          </Panel>
        </Grid>
        <Grid size={{ xs: 12, sm: 6, lg: 3 }}>
          <Panel eyebrow="Last 7 days" title="Incidents opened"
            actions={<NotchButton title="All incidents" href="/incidents"><ArrowIcon fontSize="small" /></NotchButton>}>
            <Typography sx={{ fontSize: 36, fontWeight: 650, letterSpacing: -1, lineHeight: 1.1 }}>{incidents.data ? weekTotal : "—"}</Typography>
            <Typography variant="body2" color="text.secondary" sx={{ mt: 0.75 }}>{total} in total since start</Typography>
            <Box sx={{ mt: 2 }}><PillBars data={week} highlight={6} height={110} unit=" opened" /></Box>
          </Panel>
        </Grid>
      </Grid>

      <Grid container spacing={2} sx={{ mb: 2 }}>
        <Grid size={{ xs: 12, md: 6, lg: 4 }}>
          <Panel eyebrow="Right now" title="Active incidents"
            actions={<><NotchButton title={pending ? `${pending} waiting for approval` : "Approvals"} href="/approvals" dot={pending > 0}><BellIcon fontSize="small" /></NotchButton>
              <NotchButton title="All incidents" href="/incidents"><ArrowIcon fontSize="small" /></NotchButton></>}>
            <Stack direction="row" spacing={1.5} sx={{ alignItems: "baseline" }}>
              <Typography sx={{ fontSize: 52, fontWeight: 650, letterSpacing: -2, lineHeight: 1 }}>{summary.data ? active : "—"}</Typography>
              <Typography color="text.secondary">{summary.data?.critical_active ? `${summary.data.critical_active} critical` : "none critical"}</Typography>
            </Stack>
            <Box sx={{ display: "flex", gap: 0.5, mt: 3, height: 14 }} role="img" aria-label="Active incidents by stage">
              {active === 0 ? <Box sx={{ flex: 1, borderRadius: 999, bgcolor: "action.selected" }} /> :
                stages.filter((s) => s.n > 0).map((s, i) => (
                  <Box key={s.key} sx={{ flex: s.n, borderRadius: 999, bgcolor: i === 0 ? "primary.main" : alpha(t.palette.primary.main, i === 1 ? 0.55 : 0.28) }} />
                ))}
            </Box>
            <Stack direction="row" spacing={2} sx={{ mt: 1.5, flexWrap: "wrap", rowGap: 0.5 }}>
              {stages.map((s, i) => (
                <Stack key={s.key} direction="row" spacing={0.75} sx={{ alignItems: "center" }}>
                  <Box sx={{ width: 8, height: 8, borderRadius: "50%", bgcolor: i === 0 ? "primary.main" : alpha(t.palette.primary.main, i === 1 ? 0.55 : 0.28) }} />
                  <Typography variant="caption" color="text.secondary">{s.label} <b style={{ color: t.palette.text.primary }}>{s.n}</b></Typography>
                </Stack>
              ))}
            </Stack>
          </Panel>
        </Grid>
        <Grid size={{ xs: 12, md: 6, lg: 4 }}>
          <Panel eyebrow="Latest root cause" title="AI confidence"
            actions={latest ? <NotchButton title="Open the investigation" href={`/incidents/${latest.id}`}><BoltIcon fontSize="small" /></NotchButton> : undefined}>
            <Stack direction="row" spacing={3} sx={{ alignItems: "center" }}>
              <Ring value={latest?.confidence} label="AI confidence" />
              <Box sx={{ minWidth: 0 }}>
                {latest ? (<>
                  <Typography sx={{ fontWeight: 650, fontSize: 20, lineHeight: 1.25, textTransform: "capitalize" }}>{latest.root_cause?.replaceAll("_", " ")}</Typography>
                  <MuiLink component={Link} href={`/incidents/${latest.id}`} variant="body2" underline="hover">{latest.id}</MuiLink>
                  <Box sx={{ mt: 1 }}><StatusChip label={latest.status} tone={statusTone[latest.status]} /></Box>
                </>) : <Empty text="No root cause determined yet." />}
              </Box>
            </Stack>
          </Panel>
        </Grid>
        <Grid size={{ xs: 12, md: 12, lg: 4 }}>
          <Panel eyebrow="Incidents resolved by the AI with approval" title="Resolution rate"
            actions={<NotchButton title="Evaluation" href="/evaluation"><ChartIcon fontSize="small" /></NotchButton>}>
            <Stack direction="row" spacing={3} sx={{ alignItems: "center" }}>
              <Ring value={total ? resolved / total : null} label="Resolution rate" />
              <Box>
                <Typography sx={{ fontSize: 28, fontWeight: 650, lineHeight: 1.1 }}>{resolved}<Typography component="span" color="text.secondary" sx={{ fontSize: 16 }}> of {total}</Typography></Typography>
                <Typography variant="body2" color="text.secondary">incidents resolved</Typography>
                <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>Risk of latest plan: <b style={{ color: t.palette.text.primary }}>{(inv.data?.state?.remediation_plan?.risk ?? "none").toUpperCase()}</b></Typography>
              </Box>
            </Stack>
          </Panel>
        </Grid>
      </Grid>

      <Grid container spacing={2}>
        <Grid size={{ xs: 12, lg: 8 }}>
          <Panel eyebrow="Every 15 seconds" title="Service health"
            actions={<NotchButton title="System observability" href="/system"><ArrowIcon fontSize="small" /></NotchButton>}>
            {health.isLoading ? <Loading /> : (
              <Box sx={{ overflowX: "auto" }}>
                <Table size="small">
                  <TableHead><TableRow><TableCell>Service</TableCell><TableCell>Status</TableCell><TableCell align="right">Req/s</TableCell>
                    <TableCell align="right">Errors</TableCell><TableCell align="right">p95</TableCell><TableCell sx={{ display: { xs: "none", md: "table-cell" } }}>Version</TableCell></TableRow></TableHead>
                  <TableBody>{services.map((s) => <ServiceRow key={s.name} {...s} />)}</TableBody>
                </Table>
              </Box>
            )}
          </Panel>
        </Grid>
        <Grid size={{ xs: 12, lg: 4 }}>
          <Panel eyebrow="Latest investigation" title="Agent activity"
            actions={<NotchButton title="AI agents" href="/agents"><ArrowIcon fontSize="small" /></NotchButton>}>
            {inv.data ? (
              <Stack spacing={1.5}>
                <Box><StatusChip label={inv.data.status} tone={statusTone[inv.data.status] ?? "neutral"} /></Box>
                <Stack direction="row" spacing={3}>
                  {[["Steps", Object.keys(inv.data.progress).length], ["Model calls", inv.data.usage?.calls ?? 0], ["Agent actions", agentRuns]].map(([k, v]) => (
                    <Box key={k as string}><Typography sx={{ fontSize: 24, fontWeight: 650 }}>{v}</Typography><Typography variant="caption" color="text.secondary">{k}</Typography></Box>
                  ))}
                </Stack>
                {inv.data.report?.outcome && <Typography variant="body2" color="text.secondary">{inv.data.report.outcome}</Typography>}
              </Stack>
            ) : <Empty text="No investigation yet." />}
          </Panel>
        </Grid>
        <Grid size={{ xs: 12, lg: 5 }}>
          <Panel eyebrow="Newest first" title="Recent incidents"
            actions={<NotchButton title="All incidents" href="/incidents"><ArrowIcon fontSize="small" /></NotchButton>}>
            {!summary.data ? <Loading /> : summary.data.recent.length === 0 ? <Empty text="No incidents." /> : (
              <Stack divider={<Box sx={{ borderTop: 1, borderColor: "divider" }} />}>
                {summary.data.recent.map((i) => (
                  <Stack key={i.id} direction="row" spacing={1} sx={{ alignItems: "center", py: 1, flexWrap: "wrap", rowGap: 0.5 }}>
                    <MuiLink component={Link} href={`/incidents/${i.id}`} underline="hover" sx={{ minWidth: 76, fontWeight: 600, fontSize: 13 }}>{i.id}</MuiLink>
                    <Typography variant="body2" sx={{ flex: 1, minWidth: 140 }} noWrap>{i.title}</Typography>
                    <StatusChip label={i.severity} tone={severityTone[i.severity]} />
                    <StatusChip label={i.status} tone={statusTone[i.status]} />
                  </Stack>
                ))}
              </Stack>
            )}
          </Panel>
        </Grid>
        <Grid size={{ xs: 12, md: 6, lg: 4 }}>
          <Panel eyebrow="Read-only unless approved" title="MCP tool activity"
            actions={<NotchButton title="Audit trail" href="/audit"><ArrowIcon fontSize="small" /></NotchButton>}>
            {toolCalls.length === 0 ? <Empty text="No tool calls yet." /> : (
              <Stack spacing={1}>
                {toolCalls.map((a) => (
                  <Stack key={a.id} direction="row" spacing={1} sx={{ alignItems: "center" }}>
                    <Typography variant="caption" color="text.secondary" sx={{ minWidth: 64 }}>{new Date(a.at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</Typography>
                    <Typography variant="body2" sx={{ flex: 1, minWidth: 0 }} noWrap>{String(a.details.tool ?? a.target)}</Typography>
                    <StatusChip label={a.details.ok === false ? "refused" : "ok"} tone={a.details.ok === false ? "serious" : "good"} />
                  </Stack>
                ))}
              </Stack>
            )}
          </Panel>
        </Grid>
        <Grid size={{ xs: 12, md: 6, lg: 3 }}>
          <Panel eyebrow="Latest releases" title="Deployments">
            {!deploys.data ? <Loading /> : (
              <Stack spacing={1.25}>
                {deploys.data.deployments.map((d, i) => (
                  <Box key={i}>
                    <Stack direction="row" sx={{ alignItems: "center" }}>
                      <Typography variant="body2" sx={{ flex: 1, fontWeight: 500 }} noWrap>{d.service}</Typography>
                      <Typography variant="caption" sx={{ color: d.status === "succeeded" ? "primary.main" : "warning.main", fontWeight: 600 }}>{d.version}</Typography>
                    </Stack>
                    <Typography variant="caption" color="text.secondary">{when(d.at)} · {d.status}</Typography>
                  </Box>
                ))}
              </Stack>
            )}
          </Panel>
        </Grid>
      </Grid>
    </>
  );
}
