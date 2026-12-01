"use client";
// Security: vulnerable dependencies, static-analysis findings, possible secrets (masked), authentication events.
import { useState } from "react";
import { Box, Grid, MenuItem, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography } from "@mui/material";
import { useTool } from "@/hooks/useApi";
import { Empty, Kpi, Loading, PageHeader, Problem, Section, StatusChip, type Tone } from "@/components/ui";

const REPOS = ["data/sim-repo", "backend", "mcp"];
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
  return (
    <>
      <PageHeader title="Security" subtitle="Secrets are never shown: only their type, place and a masked preview"
        action={<TextField select size="small" value={repo} onChange={(e) => setRepo(e.target.value)} sx={{ minWidth: 200 }}>{REPOS.map((r) => <MenuItem key={r} value={r}>{r}</MenuItem>)}</TextField>} />
      <Grid container spacing={2} sx={{ mb: 2 }}>
        <Grid size={{ xs: 6, md: 3 }}><Kpi label="Risk score" value={score} hint="0 is clean, 100 is worst" tone={score >= 50 ? "critical" : score > 0 ? "warning" : "good"} /></Grid>
        <Grid size={{ xs: 6, md: 3 }}><Kpi label="Vulnerable packages" value={vulns.data?.vulnerable.length ?? "—"} hint={`${vulns.data?.checked ?? 0} pinned checked`} /></Grid>
        <Grid size={{ xs: 6, md: 3 }}><Kpi label="Code findings" value={sg.data?.count ?? "—"} hint="Semgrep" /></Grid>
        <Grid size={{ xs: 6, md: 3 }}><Kpi label="Possible secrets" value={secrets.data?.count ?? "—"} tone={secrets.data?.count ? "critical" : "good"} /></Grid>
      </Grid>
      <Grid container spacing={2}>
        <Grid size={{ xs: 12, lg: 6 }}>
          <Section title="Vulnerable dependencies (OSV)">
            {vulns.error ? <Problem error={vulns.error} /> : !vulns.data ? <Loading /> : !vulns.data.vulnerable.length ? <Empty text={vulns.data.note ?? "No known advisories for pinned versions."} /> : vulns.data.vulnerable.map((v) => (
              <Box key={v.name} sx={{ mb: 1 }}><Typography><b>{v.name}=={v.version}</b> <Typography component="span" variant="body2" color="text.secondary">({v.file})</Typography></Typography>
                <Typography variant="body2" color="text.secondary">{v.advisories.slice(0, 8).join(", ")}{v.advisories.length > 8 ? ` +${v.advisories.length - 8} more` : ""}</Typography></Box>))}
          </Section>
        </Grid>
        <Grid size={{ xs: 12, lg: 6 }}>
          <Section title={`Authentication failures by address (${events.data?.window ?? "15m"})`}>
            {events.error ? <Problem error={events.error} /> : !events.data ? <Loading /> : !fails.length ? <Empty text="No failed logins." /> : (
              <>
                <Typography variant="body2" sx={{ mb: 1 }}>{totalFails} failures from {fails.length} addresses</Typography>
                {fails.slice(0, 8).map(([ip, n]) => <Typography key={ip} variant="body2">{ip}: {n}</Typography>)}
              </>
            )}
          </Section>
        </Grid>
        <Grid size={12}>
          <Section title="Static analysis (Semgrep)">
            {sg.error ? <Problem error={sg.error} /> : !sg.data ? <Loading /> : !sg.data.findings.length ? <Empty text="No findings." /> : (
              <Box sx={{ overflowX: "auto" }}><Table size="small"><TableHead><TableRow><TableCell>Severity</TableCell><TableCell>Rule</TableCell><TableCell>Where</TableCell><TableCell>Message</TableCell></TableRow></TableHead>
                <TableBody>{sg.data.findings.map((f, i) => (
                  <TableRow key={i}><TableCell><StatusChip label={f.severity} tone={sevTone[f.severity] ?? "neutral"} /></TableCell><TableCell>{f.rule}</TableCell><TableCell>{f.file}:{f.line}</TableCell><TableCell>{f.message}</TableCell></TableRow>))}
                </TableBody></Table></Box>
            )}
          </Section>
        </Grid>
        <Grid size={12}>
          <Section title="Possible secrets in code">
            {secrets.error ? <Problem error={secrets.error} /> : !secrets.data ? <Loading /> : !secrets.data.findings.length ? <Empty text="None found." /> : secrets.data.findings.map((f, i) => (
              <Typography key={i} variant="body2">{f.type} — {f.file}:{f.line} — {f.preview}</Typography>))}
          </Section>
        </Grid>
      </Grid>
    </>
  );
}
