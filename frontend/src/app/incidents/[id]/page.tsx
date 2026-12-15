"use client";
// Incident page: timeline, investigation graph, root cause, evidence, findings, remediation, approval, validation.
import { use, useState } from "react";
import {
  Alert, Box, Button, Chip, Grid, Stack, Tab, Table, TableBody, TableCell, TableHead, TableRow, Tabs, Typography,
} from "@mui/material";
import PlayIcon from "@mui/icons-material/PlayArrow";
import { useApi } from "@/hooks/useApi";
import { post } from "@/services/api";
import InvestigationGraph from "@/features/InvestigationGraph";
import ApprovalCard from "@/features/ApprovalCard";
import { HBars, Ring } from "@/components/charts";
import { Confidence, Empty, Fact, KindChip, Loading, PageHeader, Panel, Problem, Row, Section, StatusChip, severityTone, statusTone, when } from "@/components/ui";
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
  const waiting = approvals.data?.find((a) => a.status === "pending");
  const decided = (approvals.data ?? []).filter((a) => a.status !== "pending");
  const injected = s?.agent_findings.find((f) => f.statement.startsWith("Possible prompt injection"));
  const refresh = () => { approvals.mutate(); inv.mutate(); incident.mutate(); };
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
      <PageHeader crumb={`Incidents / ${i.id}`} title={i.title} subtitle={i.description === i.title ? undefined : i.description} action={
        <Button variant="contained" startIcon={<PlayIcon />} onClick={investigate} disabled={!!running || ["resolved", "cancelled"].includes(i.status)}>
          {running ? "Investigating…" : inv.data ? "Investigate again" : "Investigate"}
        </Button>} />
      {err && <Alert severity="error" sx={{ mb: 2 }}>{err}</Alert>}
      {inv.data?.status === "error" && <Alert severity="error" sx={{ mb: 2 }}>Investigation failed: {inv.data.error}</Alert>}
      {injected && (
        <Alert severity="warning" sx={{ mb: 2 }}>
          <b>Possible attack on the AI.</b> {injected.statement}
        </Alert>
      )}
      {waiting && (
        <Box sx={{ mb: 2 }}>
          <Section glow eyebrow="Needs your decision" title="The agents want to make this change">
            <ApprovalCard approval={waiting} onDone={refresh} />
          </Section>
        </Box>
      )}
      <Grid container spacing={2}>
        <Grid size={{ xs: 12, lg: 4 }}>
          <Panel glow eyebrow="What went wrong" title="Root cause">
            {top ? (
              <Stack spacing={2}>
                <Stack direction="row" spacing={2.5} sx={{ alignItems: "center" }}>
                  <Ring size={112} value={top.confidence} label="Confidence" sub="sure" />
                  <Box sx={{ minWidth: 0 }}>
                    <Typography sx={{ fontWeight: 650, fontSize: 20, lineHeight: 1.25, "&::first-letter": { textTransform: "uppercase" } }}>{top.cause.replaceAll("_", " ")}</Typography>
                    <Box sx={{ mt: 1 }}><KindChip kind={top.kind} /></Box>
                  </Box>
                </Stack>
                {s!.root_cause_candidates.length > 1 && (
                  <Box>
                    <Typography variant="caption" color="text.secondary">Other possible causes</Typography>
                    <Box sx={{ mt: 1 }}><HBars data={s!.root_cause_candidates.slice(1).map((c) => ({ label: c.cause.replaceAll("_", " "), value: c.confidence }))} format={(v) => `${Math.round(v * 100)}%`} /></Box>
                  </Box>
                )}
              </Stack>
            ) : <Empty text={running ? "Agents are collecting evidence…" : "No analysis yet. Start an investigation."} />}
          </Panel>
        </Grid>
        <Grid size={{ xs: 12, lg: 8 }}>
          <Section eyebrow={inv.data ? `Investigation ${inv.data.status.replaceAll("_", " ")}` : "Not started"} title="What the agents did">
            {graph.data ? <InvestigationGraph graph={graph.data} progress={inv.data?.progress ?? {}} /> : <Loading />}
            {top && <Box sx={{ mt: 2 }}><Typography variant="caption" color="text.secondary">Why they think so</Typography><Typography variant="body2" sx={{ mt: 0.5, maxWidth: "90ch" }}>{top.explanation.replace(/\[(observation|fact|inference|hypothesis|recommendation)\]\s*/gi, "")}</Typography></Box>}
          </Section>
        </Grid>
        <Grid size={{ xs: 12, lg: inv.data?.report ? 4 : 12 }}>
          <Panel eyebrow="Incident" title="Details">
            <Box sx={{ display: "grid", gap: 2, gridTemplateColumns: "repeat(auto-fit, minmax(130px, 1fr))" }}>
              <Fact label="Severity"><StatusChip label={i.severity} tone={severityTone[i.severity]} /></Fact>
              <Fact label="Status"><StatusChip label={i.status} tone={statusTone[i.status]} /></Fact>
              <Fact label="Created">{when(i.created_at)}</Fact>
              <Fact label="Created by">{i.created_by}</Fact>
              <Fact label="Resolved">{when(i.resolved_at)}</Fact>
              <Fact label="Services">{i.affected_services.join(", ") || "Not named"}</Fact>
            </Box>
            {decided.map((a) => (
              <Typography key={a.id} variant="body2" sx={{ mt: 2 }}>{a.action.replaceAll("_", " ")}: <b>{a.status}</b>{a.decided_by ? ` by ${a.decided_by}` : ""}{a.decision_note ? ` (${a.decision_note})` : ""}</Typography>
            ))}
          </Panel>
        </Grid>
        {inv.data?.report && (
          <Grid size={{ xs: 12, lg: 8 }}>
            <Section eyebrow={inv.data.report.outcome} title="Report">
              <Typography sx={{ mb: 1 }}>{inv.data.report.summary}</Typography>
              {inv.data.report.recommendations?.length > 0 && <Box component="ul" sx={{ pl: 2.5, my: 1 }}>{inv.data.report.recommendations.map((r) => <li key={r}><Typography variant="body2">{r}</Typography></li>)}</Box>}
              {inv.data.report.note && <Typography variant="body2" color="text.secondary">{inv.data.report.note}</Typography>}
            </Section>
          </Grid>
        )}
        <Grid size={12}>
          <Panel>
            <Tabs value={tab} onChange={(_, v) => setTab(v)} variant="scrollable" allowScrollButtonsMobile sx={{ mb: 2 }}>
              <Tab label={`Evidence (${s?.evidence.length ?? 0})`} />
              <Tab label={`Findings (${s?.agent_findings.length ?? 0})`} />
              <Tab label="Fix" />
              <Tab label="Timeline" />
              <Tab label="AI usage" />
            </Tabs>
            {tab === 0 && <EvidenceTable inv={inv.data} />}
            {tab === 1 && <FindingsTable inv={inv.data} />}
            {tab === 2 && <Remediation inv={inv.data} />}
            {tab === 3 && <Timeline events={events.data ?? []} />}
            {tab === 4 && <UsageView inv={inv.data} />}
          </Panel>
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
            <TableCell sx={{ whiteSpace: "nowrap", fontFamily: "monospace", fontSize: 12 }}>{e.id}</TableCell>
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
  const ex = inv?.state?.execution_result as { ok?: boolean; done?: { action: string; target: string }[]; error?: string; reason?: string } | null | undefined;
  if (!plan) return <Empty text="No fix proposed (yet, or none that is safe to automate)." />;
  return (
    <Grid container spacing={2}>
      <Grid size={{ xs: 12, md: 7 }}>
        <Stack spacing={1}>
          {plan.steps.map((st, n) => (
            <Row key={n}>
              <Typography sx={{ fontWeight: 600 }}>{n + 1}. {st.description}</Typography>
              <Typography variant="body2" color="text.secondary">{st.action.replaceAll("_", " ")} on {st.target}</Typography>
            </Row>
          ))}
          {!plan.steps.length && <Empty text="This cause needs a code change by a person." />}
        </Stack>
      </Grid>
      <Grid size={{ xs: 12, md: 5 }}>
        <Stack spacing={2}>
          <Fact label="Risk">{plan.risk}</Fact>
          <Fact label="Did it run?">{ex ? (ex.ok ? `Yes, ${ex.done?.length ?? 0} step(s) after approval` : `Stopped: ${ex.error ?? ex.reason ?? "not run"}`) : "No. Nothing has been changed."}</Fact>
          <Fact label="Checked afterwards">{v ? (v.passed ? "Passed" : `Failed: ${Object.entries(v.remaining ?? {}).map(([k, x]) => `${k}: ${x.join(", ")}`).join("; ")}`) : "Not yet"}</Fact>
          <Fact label="How to undo it">{plan.rollback}</Fact>
          <Fact label="What is checked">{plan.validation.join("; ")}</Fact>
        </Stack>
      </Grid>
    </Grid>
  );
}

function Timeline({ events }: { events: IncidentEvent[] }) {
  if (!events.length) return <Empty text="No events." />;
  return (
    <Box component="ol" sx={{ listStyle: "none", p: 0, m: 0 }}>{events.map((e, n) => (
      <Box component="li" key={e.id} sx={{ display: "grid", gridTemplateColumns: "20px 1fr", gap: 1.5, position: "relative", pb: n === events.length - 1 ? 0 : 2.25 }}>
        {n < events.length - 1 && <Box sx={{ position: "absolute", left: 5, top: 16, bottom: -4, width: 2, bgcolor: "divider" }} />}
        <Box sx={{ width: 12, height: 12, borderRadius: "50%", mt: 0.6, bgcolor: e.type.startsWith("approval") ? "warning.main" : "primary.main" }} />
        <Box>
          <Typography variant="body2" sx={{ fontWeight: 500, overflowWrap: "anywhere" }}>{e.message}</Typography>
          <Typography variant="caption" color="text.secondary">{when(e.at)} · {e.actor}</Typography>
        </Box>
      </Box>))}
    </Box>
  );
}

function UsageView({ inv }: { inv?: Investigation }) {
  if (!inv?.usage) return <Empty text="No model usage recorded." />;
  const u = inv.usage;
  return (
    <Box sx={{ display: "grid", gap: 2, gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))" }}>
      <Fact label="Model calls">{u.calls}</Fact>
      <Fact label="Tokens in">{u.tokens_in.toLocaleString()}</Fact>
      <Fact label="Tokens out">{u.tokens_out.toLocaleString()}</Fact>
      <Fact label="Cost">${u.cost_usd.toFixed(4)}{u.cost_complete ? "" : " (some prices not configured)"}</Fact>
      <Fact label="Models">{u.models.join(", ") || "None, rules only"}</Fact>
      <Fact label="Tool calls">{inv.state?.tool_calls ?? 0}</Fact>
      <Fact label="Rounds">{inv.state?.iterations ?? 0}</Fact>
    </Box>
  );
}
