"use client";
// Command Centre: system health, incidents, approvals, agent and tool activity, deployments, latest RCA.
import Link from "next/link";
import { Box, Grid, Link as MuiLink, Stack, Table, TableBody, TableCell, TableHead, TableRow, Typography } from "@mui/material";
import { useApi, useTool } from "@/hooks/useApi";
import { Confidence, Empty, Kpi, Loading, PageHeader, Problem, Section, StatusChip, pct, severityTone, statusTone, when } from "@/components/ui";
import type { AuditEntry, Investigation, Page, Summary } from "@/types/api";

interface Health { services: { name: string; up: boolean; version: string }[] }
interface Metrics { service: string; rps: number | null; error_rate: number | null; p95_ms: number | null }
interface Deployments { deployments: { service: string; version: string; at: string; status: string; changes: Record<string, unknown> }[] }

function ServiceRow({ name, up, version }: { name: string; up: boolean; version: string }) {
  const { data: m } = useTool<Metrics>("service_metrics", { service: name, window: "5m" }, { refreshInterval: 15000 });
  const bad = !up || (m?.error_rate ?? 0) >= 0.05 || (m?.p95_ms ?? 0) >= 1000;
  return (
    <TableRow>
      <TableCell>{name}</TableCell>
      <TableCell><StatusChip label={!up ? "down" : bad ? "degraded" : "healthy"} tone={!up ? "critical" : bad ? "serious" : "good"} /></TableCell>
      <TableCell align="right">{m?.rps?.toFixed(1) ?? "—"}</TableCell>
      <TableCell align="right">{pct(m?.error_rate)}</TableCell>
      <TableCell align="right">{m?.p95_ms != null ? `${m.p95_ms} ms` : "—"}</TableCell>
      <TableCell sx={{ display: { xs: "none", md: "table-cell" } }}>{version}</TableCell>
    </TableRow>
  );
}

export default function CommandCentre() {
  const summary = useApi<Summary>("/dashboard/summary");
  const health = useTool<Health>("service_health", {}, { refreshInterval: 15000 });
  const deploys = useTool<Deployments>("deployments_recent", { limit: 5 }, { refreshInterval: 30000 });
  const audit = useApi<Page<AuditEntry>>("/audit?limit=80");
  const latest = summary.data?.recent.find((i) => i.root_cause);
  const inv = useApi<Investigation>(summary.data?.recent[0] ? `/incidents/${summary.data.recent[0].id}/investigation` : null);
  const services = health.data?.services ?? [];
  const up = services.filter((s) => s.up).length;
  const toolCalls = (audit.data?.items ?? []).filter((a) => a.action === "tool.call").slice(0, 8);
  const agentRuns = (audit.data?.items ?? []).filter((a) => a.actor_kind === "agent").length;

  return (
    <>
      <PageHeader title="Command Centre" subtitle="What is happening now across services, incidents and the AI agents" />
      <Problem error={summary.error ?? health.error} />
      <Grid container spacing={2} sx={{ mb: 2 }}>
        <Grid size={{ xs: 6, md: 2 }}><Kpi label="System health" value={health.data ? `${up}/${services.length}` : "—"} hint="services up" tone={!health.data ? "neutral" : up === services.length ? "good" : "critical"} /></Grid>
        <Grid size={{ xs: 6, md: 2 }}><Kpi label="Active incidents" value={summary.data?.incidents_active ?? "—"} tone={summary.data?.incidents_active ? "warning" : "good"} /></Grid>
        <Grid size={{ xs: 6, md: 2 }}><Kpi label="Critical alerts" value={summary.data?.critical_active ?? "—"} tone={summary.data?.critical_active ? "critical" : "good"} /></Grid>
        <Grid size={{ xs: 6, md: 2 }}><Kpi label="Waiting approval" value={summary.data?.approvals_pending ?? "—"} tone={summary.data?.approvals_pending ? "serious" : "neutral"} /></Grid>
        <Grid size={{ xs: 6, md: 2 }}><Kpi label="AI confidence" value={latest?.confidence != null ? `${Math.round(latest.confidence * 100)}%` : "—"} hint="latest root cause" /></Grid>
        <Grid size={{ xs: 6, md: 2 }}><Kpi label="Risk level" value={(inv.data?.state?.remediation_plan?.risk ?? "none").toUpperCase()} hint="latest plan" tone={inv.data?.state?.remediation_plan?.risk === "high" ? "serious" : "neutral"} /></Grid>
      </Grid>
      <Grid container spacing={2}>
        <Grid size={{ xs: 12, lg: 7 }}>
          <Section title="Service health">
            {health.isLoading ? <Loading /> : (
              <Box sx={{ overflowX: "auto" }}>
                <Table size="small">
                  <TableHead><TableRow><TableCell>Service</TableCell><TableCell>Status</TableCell><TableCell align="right">Req/s</TableCell>
                    <TableCell align="right">Errors</TableCell><TableCell align="right">p95</TableCell><TableCell sx={{ display: { xs: "none", md: "table-cell" } }}>Version</TableCell></TableRow></TableHead>
                  <TableBody>{services.map((s) => <ServiceRow key={s.name} {...s} />)}</TableBody>
                </Table>
              </Box>
            )}
          </Section>
        </Grid>
        <Grid size={{ xs: 12, lg: 5 }}>
          <Section title="Recent RCA">
            {latest ? (
              <Stack spacing={1}>
                <MuiLink component={Link} href={`/incidents/${latest.id}`} underline="hover"><Typography variant="h6">{latest.root_cause?.replaceAll("_", " ")}</Typography></MuiLink>
                <Typography color="text.secondary">{latest.id} · {latest.title}</Typography>
                <Confidence value={latest.confidence} />
                <StatusChip label={latest.status} tone={statusTone[latest.status]} />
              </Stack>
            ) : <Empty text="No root cause determined yet." />}
          </Section>
        </Grid>
        <Grid size={{ xs: 12, lg: 7 }}>
          <Section title="Active and recent incidents" action={<MuiLink component={Link} href="/incidents">All incidents</MuiLink>}>
            {!summary.data ? <Loading /> : summary.data.recent.length === 0 ? <Empty text="No incidents." /> : (
              <Stack spacing={1}>
                {summary.data.recent.map((i) => (
                  <Stack key={i.id} direction="row" spacing={1} sx={{ alignItems: "center", flexWrap: "wrap" }}>
                    <MuiLink component={Link} href={`/incidents/${i.id}`} sx={{ minWidth: 80 }}>{i.id}</MuiLink>
                    <Typography sx={{ flex: 1, minWidth: 160 }} noWrap>{i.title}</Typography>
                    <StatusChip label={i.severity} tone={severityTone[i.severity]} />
                    <StatusChip label={i.status} tone={statusTone[i.status]} />
                  </Stack>
                ))}
              </Stack>
            )}
          </Section>
        </Grid>
        <Grid size={{ xs: 12, md: 6, lg: 5 }}>
          <Section title="Agent activity">
            {inv.data ? (
              <Stack spacing={1}>
                <Typography>Latest investigation: <b>{inv.data.status.replaceAll("_", " ")}</b></Typography>
                <Typography color="text.secondary">{Object.keys(inv.data.progress).length} steps done · {inv.data.usage?.calls ?? 0} model calls · {agentRuns} agent tool calls in the recent audit</Typography>
                {inv.data.report?.outcome && <Typography>{inv.data.report.outcome}</Typography>}
              </Stack>
            ) : <Empty text="No investigation yet." />}
          </Section>
        </Grid>
        <Grid size={{ xs: 12, md: 6 }}>
          <Section title="MCP tool activity">
            {toolCalls.length === 0 ? <Empty text="No tool calls yet." /> : toolCalls.map((a) => (
              <Stack key={a.id} direction="row" spacing={1} sx={{ py: 0.25 }}>
                <Typography variant="body2" sx={{ minWidth: 70 }} color="text.secondary">{new Date(a.at).toLocaleTimeString()}</Typography>
                <Typography variant="body2" sx={{ minWidth: 150 }}>{a.actor}</Typography>
                <Typography variant="body2" sx={{ flex: 1 }}>{String(a.details.tool ?? a.target)}</Typography>
                <StatusChip label={a.details.ok === false ? "refused" : "ok"} tone={a.details.ok === false ? "serious" : "good"} />
              </Stack>
            ))}
          </Section>
        </Grid>
        <Grid size={{ xs: 12, md: 6 }}>
          <Section title="Recent deployments">
            {!deploys.data ? <Loading /> : deploys.data.deployments.map((d, i) => (
              <Stack key={i} direction="row" spacing={1} sx={{ py: 0.25, alignItems: "center" }}>
                <Typography variant="body2" sx={{ minWidth: 150 }}>{d.service}</Typography>
                <Typography variant="body2" sx={{ minWidth: 60 }}>{d.version}</Typography>
                <Typography variant="body2" color="text.secondary" sx={{ flex: 1 }}>{when(d.at)}</Typography>
                <StatusChip label={d.status} tone={d.status === "succeeded" ? "good" : "serious"} />
              </Stack>
            ))}
          </Section>
        </Grid>
      </Grid>
    </>
  );
}
