"use client";
// Security: vulnerable dependencies, static-analysis findings, possible secrets (masked), authentication events.
import { useState } from "react";
import { Box, Grid, MenuItem, Stack, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography } from "@mui/material";
import { useTool } from "@/hooks/useApi";
import { HBars, Ring } from "@/components/charts";
import { Empty, Kpi, Loading, PageHeader, Panel, Problem, Row, Section, StatusChip, useToneColor, type Tone } from "@/components/ui";

const REPOS = [{ value: "data/sim-repo", label: "Simulated payments app" }, { value: "backend", label: "AegisOps backend" }, { value: "mcp", label: "AegisOps MCP server" }];
interface Vulns { checked: number; vulnerable: { name: string; version: string; advisories: string[]; file: string }[]; note?: string }
interface Semgrep { findings: { rule: string; severity: string; file: string; line: number; message: string }[]; count: number }
interface Secrets { findings: { type: string; file: string; line: number; preview: string }[]; count: number }
interface Events { auth_failures_by_ip: Record<string, number>; requests_by_ip: Record<string, number>; window: string }
const sevTone: Record<string, Tone> = { error: "critical", warning: "serious", info: "neutral" };

export default function Security() {
  const [repo, setRepo] = useState("data/sim-repo");
  const vulns = useTool<Vulns>("dependency_vulnerabilities", { repo });
  const sg = useTool<Semgrep>("semgrep_scan", { repo });
  const secrets = useTool<Secrets>("secret_scan", { repo });
  const events = useTool<Events>("security_events", { window: "15m" }, { refreshInterval: 20000 });
  const fails = Object.entries(events.data?.auth_failures_by_ip ?? {});
  const totalFails = fails.reduce((s, [, n]) => s + n, 0);
  const score = Math.min(100, (vulns.data?.vulnerable.length ?? 0) * 25 + (secrets.data?.count ?? 0) * 30 + (sg.data?.findings.filter((f) => f.severity === "error").length ?? 0) * 10);
  const ready = Boolean(vulns.data && sg.data && secrets.data);
  const tone: Tone = score >= 50 ? "critical" : score > 0 ? "warning" : "good";
  const riskColor = useToneColor(tone);
  return (
    <>
      <PageHeader title="Security" subtitle="Secrets are never shown: only their type, place and a masked preview"
        action={<TextField select size="small" label="Project" value={repo} onChange={(e) => setRepo(e.target.value)} sx={{ minWidth: 200 }}>{REPOS.map((r) => <MenuItem key={r.value} value={r.value}>{r.label}</MenuItem>)}</TextField>} />
      <Grid container spacing={2} sx={{ mb: 2 }}>
        <Grid size={{ xs: 12, md: 4 }}>
          <Panel glow eyebrow="0 is clean, 100 is worst" title="Risk score">
            <Stack direction="row" spacing={2.5} sx={{ alignItems: "center" }}>
              <Ring size={112} value={ready ? score / 100 : null} text={ready ? String(score) : "—"} label="Risk score" color={riskColor} />
              <StatusChip label={!ready ? "checking" : score >= 50 ? "needs work" : score > 0 ? "some findings" : "clean"} tone={ready ? tone : "neutral"} />
            </Stack>
          </Panel>
        </Grid>
        <Grid size={{ xs: 12, sm: 4, md: 8 / 3 }}><Kpi label="Vulnerable packages" value={vulns.data?.vulnerable.length ?? "—"} hint={`${vulns.data?.checked ?? 0} exact versions checked`} tone={vulns.data ? (vulns.data.vulnerable.length ? "serious" : "good") : undefined} /></Grid>
        <Grid size={{ xs: 12, sm: 4, md: 8 / 3 }}><Kpi label="Code findings" value={sg.data?.count ?? "—"} hint="risky patterns, found by Semgrep" tone={sg.data ? (sg.data.count ? "warning" : "good") : undefined} /></Grid>
        <Grid size={{ xs: 12, sm: 4, md: 8 / 3 }}><Kpi label="Possible secrets" value={secrets.data?.count ?? "—"} hint="passwords or keys in code" tone={secrets.data ? (secrets.data.count ? "critical" : "good") : undefined} /></Grid>
      </Grid>
      <Grid container spacing={2}>
        <Grid size={{ xs: 12, lg: 6 }}>
          <Section eyebrow="Checked against the public OSV list" title="Vulnerable packages">
            {vulns.error ? <Problem error={vulns.error} /> : !vulns.data ? <Loading /> : !vulns.data.vulnerable.length ? <Empty text={vulns.data.note ?? "No known advisories for pinned versions."} /> : vulns.data.vulnerable.map((v) => (
              <Row key={v.name} sx={{ mb: 1 }}><Typography><b>{v.name}=={v.version}</b> <Typography component="span" variant="body2" color="text.secondary">({v.file})</Typography></Typography>
                <Typography variant="body2" color="text.secondary">{v.advisories.slice(0, 8).join(", ")}{v.advisories.length > 8 ? ` +${v.advisories.length - 8} more` : ""}</Typography></Row>))}
          </Section>
        </Grid>
        <Grid size={{ xs: 12, lg: 6 }}>
          <Section eyebrow={`Last ${events.data?.window ?? "15m"}`} title="Failed sign-ins by address">
            {events.error ? <Problem error={events.error} /> : !events.data ? <Loading /> : !fails.length ? <Empty text="No failed logins." /> : (
              <>
                <Typography variant="body2" sx={{ mb: 2 }}>{totalFails} failures from {fails.length} addresses</Typography>
                <HBars data={[...fails].sort((a, b) => b[1] - a[1]).slice(0, 8).map(([label, value]) => ({ label, value }))} />
              </>
            )}
          </Section>
        </Grid>
        <Grid size={12}>
          <Section eyebrow="Semgrep" title="Risky code patterns">
            {sg.error ? <Problem error={sg.error} /> : !sg.data ? <Loading /> : !sg.data.findings.length ? <Empty text="No findings." /> : (
              <Box sx={{ overflowX: "auto" }}><Table size="small"><TableHead><TableRow><TableCell>Severity</TableCell><TableCell>Rule</TableCell><TableCell>Where</TableCell><TableCell>Message</TableCell></TableRow></TableHead>
                <TableBody>{sg.data.findings.map((f, i) => (
                  <TableRow key={i} hover><TableCell><StatusChip label={f.severity} tone={sevTone[f.severity] ?? "neutral"} /></TableCell><TableCell>{f.rule}</TableCell><TableCell>{f.file}:{f.line}</TableCell><TableCell>{f.message}</TableCell></TableRow>))}
                </TableBody></Table></Box>
            )}
          </Section>
        </Grid>
        <Grid size={12}>
          <Section eyebrow="Masked, never shown in full" title="Possible secrets in code">
            {secrets.error ? <Problem error={secrets.error} /> : !secrets.data ? <Loading /> : !secrets.data.findings.length ? <Empty text="None found." /> : secrets.data.findings.map((f, i) => (
              <Row key={i} sx={{ mb: 1 }}><Typography variant="body2" sx={{ overflowWrap: "anywhere" }}><b>{f.type}</b> in {f.file}:{f.line} <code>{f.preview}</code></Typography></Row>))}
          </Section>
        </Grid>
      </Grid>
    </>
  );
}
