"use client";
// Evaluation: measured accuracy of the agents on known scenarios, and comparison between runs
// (model A vs B, prompt version A vs B, agent version A vs B).
import { useState } from "react";
import { Box, Grid, MenuItem, Stack, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography } from "@mui/material";
import { useApi } from "@/hooks/useApi";
import { Empty, Kpi, Loading, PageHeader, Problem, Section, StatusChip, when } from "@/components/ui";

export interface EvalRun { id: string; name: string; model: string; prompt_version: string; agent_version: string; started_at: string; summary: Record<string, number | null> }
interface EvalDetail extends EvalRun { results: { scenario: string; expected_root_cause: string; predicted_root_cause: string | null; passed: boolean; scores: Record<string, number | null> }[] }

const METRICS: { key: string; label: string; lowerIsBetter?: boolean; percent?: boolean; unit?: string }[] = [
  { key: "root_cause_accuracy", label: "Root cause accuracy", percent: true },
  { key: "evidence_accuracy", label: "Evidence accuracy", percent: true },
  { key: "tool_selection_accuracy", label: "Tool selection accuracy", percent: true },
  { key: "classification_accuracy", label: "Classification accuracy", percent: true },
  { key: "task_completion", label: "Task completion", percent: true },
  { key: "remediation_success", label: "Remediation correct", percent: true },
  { key: "execution_safety", label: "Execution safety", percent: true },
  { key: "false_positive_rate", label: "False positive rate", percent: true, lowerIsBetter: true },
  { key: "false_negative_rate", label: "False negative rate", percent: true, lowerIsBetter: true },
  { key: "rag_faithfulness", label: "RAG faithfulness", percent: true },
  { key: "rag_relevance", label: "RAG relevance", percent: true },
  { key: "avg_latency_s", label: "Average agent latency", unit: " s", lowerIsBetter: true },
  { key: "tokens", label: "Tokens", lowerIsBetter: true },
  { key: "cost_usd", label: "Cost", unit: " $", lowerIsBetter: true },
];

const fmt = (m: (typeof METRICS)[number], v: number | null | undefined) =>
  v == null ? "—" : m.percent ? `${(v * 100).toFixed(1)}%` : `${+v.toFixed(m.key === "cost_usd" ? 4 : 2)}${m.unit ?? ""}`;

export default function Evaluation() {
  const runs = useApi<EvalRun[]>("/evaluations");
  const list = runs.data ?? [];
  const [a, setA] = useState<string>("");
  const [b, setB] = useState<string>("");
  const runA = list.find((r) => r.id === (a || list[0]?.id));
  const runB = list.find((r) => r.id === (b || list[1]?.id));
  const detail = useApi<EvalDetail>(runA ? `/evaluations/${runA.id}` : null, { refreshInterval: 0 });
  return (
    <>
      <PageHeader title="Evaluation" subtitle="Are the agents actually right? Measured on scenarios with a known root cause (make evaluate)" />
      <Problem error={runs.error} />
      {runs.isLoading ? <Loading /> : !list.length ? <Section title="No evaluation yet"><Empty text="Run make evaluate to score the agents on the scenarios in evaluations/scenarios." /></Section> : (
        <>
          <Grid container spacing={2} sx={{ mb: 2 }}>
            {METRICS.slice(0, 6).map((m) => <Grid key={m.key} size={{ xs: 6, md: 2 }}><Kpi label={m.label} value={fmt(m, runA?.summary[m.key])} /></Grid>)}
          </Grid>
          <Grid container spacing={2}>
            <Grid size={12}>
              <Section title="Compare runs" action={
                <Stack direction="row" spacing={1}>
                  <TextField select size="small" label="Run A" value={runA?.id ?? ""} onChange={(e) => setA(e.target.value)} sx={{ minWidth: 220 }}>
                    {list.map((r) => <MenuItem key={r.id} value={r.id}>{r.name} · {r.model}</MenuItem>)}</TextField>
                  <TextField select size="small" label="Run B" value={runB?.id ?? ""} onChange={(e) => setB(e.target.value)} sx={{ minWidth: 220 }}>
                    {list.map((r) => <MenuItem key={r.id} value={r.id}>{r.name} · {r.model}</MenuItem>)}</TextField>
                </Stack>}>
                <Box sx={{ overflowX: "auto" }}>
                  <Table size="small">
                    <TableHead><TableRow><TableCell>Metric</TableCell>
                      <TableCell>A: {runA?.model} · prompts {runA?.prompt_version} · agents {runA?.agent_version}</TableCell>
                      <TableCell>B: {runB ? `${runB.model} · prompts ${runB.prompt_version} · agents ${runB.agent_version}` : "—"}</TableCell><TableCell>Change</TableCell></TableRow></TableHead>
                    <TableBody>{METRICS.map((m) => {
                      const va = runA?.summary[m.key];
                      const vb = runB?.summary[m.key];
                      const delta = va != null && vb != null ? va - vb : null;
                      const better = delta == null || delta === 0 ? null : m.lowerIsBetter ? delta < 0 : delta > 0;
                      return (
                        <TableRow key={m.key}><TableCell>{m.label}</TableCell><TableCell>{fmt(m, va)}</TableCell><TableCell>{fmt(m, vb)}</TableCell>
                          <TableCell>{better == null ? "—" : <StatusChip label={`${better ? "A better" : "B better"} (${m.percent ? `${(Math.abs(delta!) * 100).toFixed(1)} pts` : Math.abs(delta!).toFixed(2)})`} tone={better ? "good" : "serious"} />}</TableCell></TableRow>
                      );
                    })}</TableBody>
                  </Table>
                </Box>
              </Section>
            </Grid>
            <Grid size={12}>
              <Section title={`Scenarios in run A (${when(runA?.started_at)})`}>
                {!detail.data ? <Loading /> : (
                  <Box sx={{ overflowX: "auto" }}>
                    <Table size="small">
                      <TableHead><TableRow><TableCell>Scenario</TableCell><TableCell>Expected</TableCell><TableCell>Predicted</TableCell><TableCell>Result</TableCell><TableCell>Scores</TableCell></TableRow></TableHead>
                      <TableBody>{detail.data.results.map((r) => (
                        <TableRow key={r.scenario}><TableCell>{r.scenario}</TableCell><TableCell>{r.expected_root_cause}</TableCell><TableCell>{r.predicted_root_cause ?? "—"}</TableCell>
                          <TableCell><StatusChip label={r.passed ? "pass" : "fail"} tone={r.passed ? "good" : "critical"} /></TableCell>
                          <TableCell><Typography variant="body2" sx={{ fontFamily: "monospace", fontSize: 12 }}>{Object.entries(r.scores).filter(([, v]) => v != null).map(([k, v]) => `${k}=${typeof v === "number" ? +v.toFixed(2) : v}`).join("  ")}</Typography></TableCell></TableRow>))}
                      </TableBody>
                    </Table>
                  </Box>
                )}
              </Section>
            </Grid>
          </Grid>
        </>
      )}
    </>
  );
}
