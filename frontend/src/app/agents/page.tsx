"use client";
// Agent observability: runs, transitions, tool calls, latency, tokens, errors, confidence. Deep traces live in Langfuse.
import Link from "next/link";
import { Box, Button, Grid, Link as MuiLink, Stack, Table, TableBody, TableCell, TableHead, TableRow } from "@mui/material";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useTheme } from "@mui/material";
import { useApi } from "@/hooks/useApi";
import { Empty, Kpi, Loading, PageHeader, Problem, Section, StatusChip, statusTone, when } from "@/components/ui";
import { series } from "@/theme/theme";
import type { AgentRun, Usage } from "@/types/api";

interface Row { incident_id: string; status: string; usage: Usage; agent_runs: AgentRun[]; updated_at: string; outcome: string | null }

export default function Agents() {
  const t = useTheme();
  const { data, error, isLoading } = useApi<Row[]>("/investigations?limit=50");
  const rows = data ?? [];
  const perAgent: Record<string, { agent: string; runs: number; tools: number; tokens: number; ms: number; errors: number }> = {};
  rows.forEach((r) => (r.agent_runs ?? []).forEach((a) => {
    const x = (perAgent[a.agent] ??= { agent: a.agent, runs: 0, tools: 0, tokens: 0, ms: 0, errors: 0 });
    x.runs += 1; x.tools += a.tool_calls ?? 0; x.tokens += (a.tokens_in ?? 0) + (a.tokens_out ?? 0);
    x.ms += a.latency_ms ?? 0; x.errors += a.status === "error" ? 1 : 0;
  }));
  const agents = Object.values(perAgent).sort((a, b) => b.tokens - a.tokens);
  const total = rows.reduce((s, r) => ({ calls: s.calls + (r.usage?.calls ?? 0), tokens: s.tokens + (r.usage?.tokens_in ?? 0) + (r.usage?.tokens_out ?? 0),
    cost: s.cost + (r.usage?.cost_usd ?? 0), errors: s.errors + (r.usage?.errors ?? 0) }), { calls: 0, tokens: 0, cost: 0, errors: 0 });
  return (
    <>
      <PageHeader title="Agent observability" subtitle="What the agents did, how long it took, and what it cost"
        action={<Stack direction="row" spacing={1}>
          <Button variant="outlined" href="http://127.0.0.1:3103" target="_blank" rel="noreferrer">Open Langfuse traces</Button>
          <Button variant="outlined" href="http://127.0.0.1:3101/d/aegisops-self" target="_blank" rel="noreferrer">Grafana</Button></Stack>} />
      <Problem error={error} />
      <Grid container spacing={2} sx={{ mb: 2 }}>
        <Grid size={{ xs: 6, md: 3 }}><Kpi label="Investigations" value={rows.length} /></Grid>
        <Grid size={{ xs: 6, md: 3 }}><Kpi label="Model calls" value={total.calls} hint={`${total.errors} errors`} tone={total.errors ? "warning" : "good"} /></Grid>
        <Grid size={{ xs: 6, md: 3 }}><Kpi label="Tokens" value={total.tokens.toLocaleString()} /></Grid>
        <Grid size={{ xs: 6, md: 3 }}><Kpi label="Model cost" value={`$${total.cost.toFixed(4)}`} hint="local models cost $0" /></Grid>
      </Grid>
      <Grid container spacing={2}>
        <Grid size={{ xs: 12, lg: 6 }}>
          <Section title="Tokens by agent">
            {agents.length === 0 ? <Empty text="No agent runs yet." /> : (
              <ResponsiveContainer width="100%" height={260}>
                <BarChart data={agents} layout="vertical" margin={{ left: 40 }}>
                  <CartesianGrid stroke={t.palette.divider} horizontal={false} />
                  <XAxis type="number" stroke={t.palette.text.secondary} fontSize={12} />
                  <YAxis type="category" dataKey="agent" stroke={t.palette.text.secondary} fontSize={12} width={130} />
                  <Tooltip contentStyle={{ background: t.palette.background.paper, border: `1px solid ${t.palette.divider}` }} />
                  <Bar dataKey="tokens" fill={series[0]} radius={[0, 4, 4, 0]} />
                </BarChart>
              </ResponsiveContainer>
            )}
          </Section>
        </Grid>
        <Grid size={{ xs: 12, lg: 6 }}>
          <Section title="Per agent">
            {isLoading ? <Loading /> : (
              <Box sx={{ overflowX: "auto" }}>
                <Table size="small">
                  <TableHead><TableRow><TableCell>Agent</TableCell><TableCell align="right">Runs</TableCell><TableCell align="right">Tool calls</TableCell>
                    <TableCell align="right">Model time</TableCell><TableCell align="right">Errors</TableCell></TableRow></TableHead>
                  <TableBody>{agents.map((a) => (
                    <TableRow key={a.agent}><TableCell>{a.agent}</TableCell><TableCell align="right">{a.runs}</TableCell><TableCell align="right">{a.tools}</TableCell>
                      <TableCell align="right">{(a.ms / 1000).toFixed(1)} s</TableCell><TableCell align="right">{a.errors}</TableCell></TableRow>))}
                  </TableBody>
                </Table>
              </Box>
            )}
          </Section>
        </Grid>
        <Grid size={12}>
          <Section title="Recent investigations">
            <Box sx={{ overflowX: "auto" }}>
              <Table size="small">
                <TableHead><TableRow><TableCell>Incident</TableCell><TableCell>Status</TableCell><TableCell>Outcome</TableCell><TableCell align="right">Model calls</TableCell>
                  <TableCell align="right">Tokens</TableCell><TableCell>Models</TableCell><TableCell>Updated</TableCell></TableRow></TableHead>
                <TableBody>{rows.map((r) => (
                  <TableRow key={r.incident_id}>
                    <TableCell><MuiLink component={Link} href={`/incidents/${r.incident_id}`}>{r.incident_id}</MuiLink></TableCell>
                    <TableCell><StatusChip label={r.status} tone={statusTone[r.status] ?? "neutral"} /></TableCell>
                    <TableCell>{r.outcome ?? "—"}</TableCell><TableCell align="right">{r.usage?.calls ?? 0}</TableCell>
                    <TableCell align="right">{((r.usage?.tokens_in ?? 0) + (r.usage?.tokens_out ?? 0)).toLocaleString()}</TableCell>
                    <TableCell>{(r.usage?.models ?? []).join(", ")}</TableCell><TableCell>{when(r.updated_at)}</TableCell>
                  </TableRow>))}
                </TableBody>
              </Table>
            </Box>
          </Section>
        </Grid>
      </Grid>
    </>
  );
}
