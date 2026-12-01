"use client";
// Incident page: timeline, investigation graph, root cause, evidence, findings, remediation, approval, validation.
import { use, useState } from "react";
import {
  Alert, Box, Button, Chip, Grid, Stack, Tab, Table, TableBody, TableCell, TableHead, TableRow, Tabs, TextField, Typography,
} from "@mui/material";
import PlayIcon from "@mui/icons-material/PlayArrow";
import { useApi } from "@/hooks/useApi";
import { post } from "@/services/api";
import InvestigationGraph from "@/features/InvestigationGraph";
import { Confidence, Empty, KindChip, Loading, PageHeader, Problem, Section, StatusChip, severityTone, statusTone, when } from "@/components/ui";
import type { Approval, Incident, IncidentEvent, Investigation } from "@/types/api";

export default function IncidentPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const incident = useApi<Incident>(`/incidents/${id}`);
  const events = useApi<IncidentEvent[]>(`/incidents/${id}/events`);
  const inv = useApi<Investigation>(`/incidents/${id}/investigation`, { shouldRetryOnError: false });
  const graph = useApi<{ nodes: string[]; edges: string[][] }>("/investigations/graph", { refreshInterval: 0 });
  const approvals = useApi<Approval[]>(`/approvals?incident_id=${id}`);
  const [tab, setTab] = useState(0);
  const [err, setErr] = useState<string | null>(null);
  const i = incident.data;
  const s = inv.data?.state;
  const top = s?.root_cause_candidates?.[0];
  const running = inv.data && ["queued", "running"].includes(inv.data.status);

  async function investigate() {
    setErr(null);
    try {
      await post(`/incidents/${id}/investigate`);
      inv.mutate();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    }
  }

  if (incident.error) return <Problem error={incident.error} />;
  if (!i) return <Loading rows={8} />;
  return (
    <>
      <PageHeader title={`${i.id} · ${i.title}`} subtitle={i.description} action={
        <Button variant="contained" startIcon={<PlayIcon />} onClick={investigate} disabled={!!running || ["resolved", "cancelled"].includes(i.status)}>
          {running ? "Investigating…" : inv.data ? "Investigate again" : "Investigate"}
        </Button>} />
      {err && <Alert severity="error" sx={{ mb: 2 }}>{err}</Alert>}
      {inv.data?.status === "error" && <Alert severity="error" sx={{ mb: 2 }}>Investigation failed: {inv.data.error}</Alert>}
      <Stack direction="row" spacing={1} sx={{ mb: 2, flexWrap: "wrap", gap: 1 }}>
        <StatusChip label={i.severity} tone={severityTone[i.severity]} />
        <StatusChip label={i.status} tone={statusTone[i.status]} />
        {i.affected_services.map((x) => <Chip key={x} size="small" label={x} />)}
        <Typography color="text.secondary" variant="body2" sx={{ alignSelf: "center" }}>Created {when(i.created_at)} by {i.created_by}</Typography>
      </Stack>
      <Grid container spacing={2}>
        <Grid size={{ xs: 12, lg: 8 }}>
          <Section title={`Agent investigation${inv.data ? ` · ${inv.data.status.replaceAll("_", " ")}` : ""}`}>
            {graph.data ? <InvestigationGraph graph={graph.data} progress={inv.data?.progress ?? {}} /> : <Loading />}
          </Section>
        </Grid>
        <Grid size={{ xs: 12, lg: 4 }}>
          <Section title="Root cause">
            {top ? (
              <Stack spacing={1.2}>
                <Typography variant="h6">{top.cause.replaceAll("_", " ")}</Typography>
                <Stack direction="row" spacing={1}><KindChip kind={top.kind} /></Stack>
                <Confidence value={top.confidence} />
                <Typography variant="body2">{top.explanation}</Typography>
                {s!.root_cause_candidates.slice(1).map((c) => (
                  <Typography key={c.cause} variant="body2" color="text.secondary">Alternative: {c.cause.replaceAll("_", " ")} ({Math.round(c.confidence * 100)}%, {c.kind})</Typography>
                ))}
              </Stack>
            ) : <Empty text={running ? "Agents are collecting evidence…" : "No analysis yet. Start an investigation."} />}
          </Section>
        </Grid>
        <Grid size={12}>
          <ApprovalPanel approvals={approvals.data ?? []} onDone={() => { approvals.mutate(); inv.mutate(); incident.mutate(); }} />
        </Grid>
        {inv.data?.report && (
          <Grid size={12}>
            <Section title={`Report · ${inv.data.report.outcome}`}>
              <Typography sx={{ mb: 1 }}>{inv.data.report.summary}</Typography>
              {inv.data.report.recommendations?.length > 0 && <ul>{inv.data.report.recommendations.map((r) => <li key={r}><Typography variant="body2">{r}</Typography></li>)}</ul>}
              {inv.data.report.note && <Typography variant="body2" color="text.secondary">{inv.data.report.note}</Typography>}
            </Section>
          </Grid>
        )}
        <Grid size={12}>
          <Box sx={{ borderBottom: 1, borderColor: "divider" }}>
            <Tabs value={tab} onChange={(_, v) => setTab(v)} variant="scrollable" allowScrollButtonsMobile>
              <Tab label={`Evidence (${s?.evidence.length ?? 0})`} />
              <Tab label={`Findings (${s?.agent_findings.length ?? 0})`} />
              <Tab label="Remediation" />
              <Tab label="Timeline" />
              <Tab label="Usage" />
            </Tabs>
          </Box>
          <Box sx={{ pt: 2 }}>
            {tab === 0 && <EvidenceTable inv={inv.data} />}
            {tab === 1 && <FindingsTable inv={inv.data} />}
            {tab === 2 && <Remediation inv={inv.data} />}
            {tab === 3 && <Timeline events={events.data ?? []} />}
            {tab === 4 && <UsageView inv={inv.data} />}
          </Box>
        </Grid>
      </Grid>
    </>
  );
}

function EvidenceTable({ inv }: { inv?: Investigation }) {
  const rows = inv?.state?.evidence ?? [];
  if (!rows.length) return <Empty text="No evidence collected yet." />;
  return (
    <Box sx={{ overflowX: "auto" }}>
      <Table size="small">
        <TableHead><TableRow><TableCell>ID</TableCell><TableCell>Source</TableCell><TableCell>Kind</TableCell><TableCell>Summary</TableCell><TableCell>Signals</TableCell></TableRow></TableHead>
        <TableBody>{rows.map((e) => (
          <TableRow key={e.id}>
            <TableCell sx={{ whiteSpace: "nowrap" }}>{e.id}</TableCell>
            <TableCell>{e.source}<Typography variant="caption" display="block" color="text.secondary">{e.tool}</Typography></TableCell>
            <TableCell><StatusChip label={e.live ? "live system" : "retrieved knowledge"} tone={e.live ? "good" : "neutral"} /></TableCell>
            <TableCell sx={{ maxWidth: 520 }}>{e.summary}</TableCell>
            <TableCell>{e.signals.map((g) => <Chip key={g} size="small" label={g} sx={{ m: 0.25 }} />)}</TableCell>
          </TableRow>))}
        </TableBody>
      </Table>
    </Box>
  );
}

function FindingsTable({ inv }: { inv?: Investigation }) {
  const rows = inv?.state?.agent_findings ?? [];
  if (!rows.length) return <Empty text="No findings yet." />;
  return (
    <Box sx={{ overflowX: "auto" }}>
      <Table size="small">
        <TableHead><TableRow><TableCell>Agent</TableCell><TableCell>Kind</TableCell><TableCell>Statement</TableCell><TableCell>Confidence</TableCell><TableCell>Evidence</TableCell></TableRow></TableHead>
        <TableBody>{rows.map((f, n) => (
          <TableRow key={n}>
            <TableCell>{f.agent}</TableCell><TableCell><KindChip kind={f.kind} /></TableCell>
            <TableCell sx={{ maxWidth: 560 }}>{f.statement}</TableCell><TableCell><Confidence value={f.confidence} /></TableCell>
            <TableCell>{f.evidence_ids.join(", ") || "—"}</TableCell>
          </TableRow>))}
        </TableBody>
      </Table>
    </Box>
  );
}

function Remediation({ inv }: { inv?: Investigation }) {
  const plan = inv?.state?.remediation_plan;
  const v = inv?.state?.validation_result;
  const ex = inv?.state?.execution_result as { ok?: boolean; done?: { action: string; target: string }[]; error?: string } | null | undefined;
  if (!plan) return <Empty text="No remediation plan (yet, or none safe to automate)." />;
  return (
    <Grid container spacing={2}>
      <Grid size={{ xs: 12, md: 6 }}>
        <Section title={`Plan · risk ${plan.risk}`}>
          <ol>{plan.steps.map((st, n) => <li key={n}><Typography><b>{st.action}</b> on {st.target} — {st.description} <Chip size="small" label={st.permission} /></Typography></li>)}</ol>
          <Typography variant="body2"><b>Rollback:</b> {plan.rollback}</Typography>
          <Typography variant="body2"><b>Validation:</b> {plan.validation.join("; ")}</Typography>
        </Section>
      </Grid>
      <Grid size={{ xs: 12, md: 6 }}>
        <Section title="Execution and validation">
          <Stack spacing={1}>
            <Typography>Execution: {ex ? (ex.ok ? `done (${ex.done?.length ?? 0} steps)` : `stopped: ${ex.error ?? "not run"}`) : "not run"}</Typography>
            <Typography>Validation: {v ? (v.passed ? "passed" : `failed — ${JSON.stringify(v.remaining)}`) : "not run"}</Typography>
            {v?.checked && <Typography variant="body2" color="text.secondary">Checked: {v.checked.join(", ")}</Typography>}
          </Stack>
        </Section>
      </Grid>
    </Grid>
  );
}

function Timeline({ events }: { events: IncidentEvent[] }) {
  if (!events.length) return <Empty text="No events." />;
  return (
    <Stack spacing={1}>{events.map((e) => (
      <Stack key={e.id} direction="row" spacing={2}>
        <Typography variant="body2" color="text.secondary" sx={{ minWidth: 170 }}>{when(e.at)}</Typography>
        <Typography variant="body2" sx={{ minWidth: 140 }}>{e.actor}</Typography>
        <Typography variant="body2">{e.message}</Typography>
      </Stack>))}
    </Stack>
  );
}

function UsageView({ inv }: { inv?: Investigation }) {
  if (!inv?.usage) return <Empty text="No model usage recorded." />;
  const u = inv.usage;
  return (
    <Stack spacing={1}>
      <Typography>{u.calls} model calls · {u.tokens_in.toLocaleString()} tokens in · {u.tokens_out.toLocaleString()} tokens out · cost ${u.cost_usd.toFixed(4)}{u.cost_complete ? "" : " (some prices not configured)"}</Typography>
      <Typography color="text.secondary">Models: {u.models.join(", ") || "—"} · tool calls {inv.state?.tool_calls ?? 0} · rounds {inv.state?.iterations ?? 0}</Typography>
    </Stack>
  );
}

function ApprovalPanel({ approvals, onDone }: { approvals: Approval[]; onDone: () => void }) {
  const [note, setNote] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const pending = approvals.find((a) => a.status === "pending");
  const decided = approvals.filter((a) => a.status !== "pending");
  if (!pending && !decided.length) return null;
  async function decide(ok: boolean) {
    setErr(null);
    try {
      await post(`/approvals/${pending!.id}/${ok ? "approve" : "reject"}`, { note: note || null });
      onDone();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    }
  }
  return (
    <Section title="Human approval">
      {err && <Alert severity="error" sx={{ mb: 1 }}>{err}</Alert>}
      {pending && (
        <Alert severity="warning" sx={{ mb: decided.length ? 2 : 0 }}>
          <Typography sx={{ fontWeight: 600 }}>The agents want to: {pending.action}</Typography>
          <Typography variant="body2">Risk {pending.risk} · {pending.reason} · rollback: {pending.rollback ?? "—"}</Typography>
          <Typography variant="body2">Tools it may use: {pending.params.tools?.join(", ")}</Typography>
          <Stack direction={{ xs: "column", sm: "row" }} spacing={1} sx={{ mt: 1.5 }}>
            <TextField size="small" label="Note (optional)" value={note} onChange={(e) => setNote(e.target.value)} sx={{ flex: 1 }} />
            <Button variant="contained" color="success" onClick={() => decide(true)}>Approve</Button>
            <Button variant="outlined" color="inherit" onClick={() => decide(false)}>Reject</Button>
          </Stack>
        </Alert>
      )}
      {decided.map((a) => (
        <Typography key={a.id} variant="body2">{a.action}: <b>{a.status}</b> by {a.decided_by} {a.decision_note ? `(${a.decision_note})` : ""} · {when(a.decided_at)}</Typography>
      ))}
    </Section>
  );
}
