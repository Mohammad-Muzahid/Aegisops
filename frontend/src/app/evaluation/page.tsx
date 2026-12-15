"use client";
// Evaluation: measured accuracy of the agents on known scenarios, and comparison between runs
// (model A vs B, prompt version A vs B, agent version A vs B).
import { useState } from "react";
import { Box, Grid, LinearProgress, MenuItem, Stack, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography } from "@mui/material";
import { useApi } from "@/hooks/useApi";
import { Ring } from "@/components/charts";
import { Empty, Loading, PageHeader, Panel, Problem, Section, StatusChip, when } from "@/components/ui";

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

const model = (m?: string) => (m === "fake" ? "Rules only, no AI" : m ?? "—");

const fmt = (m: (typeof METRICS)[number], v: number | null | undefined) =>
  v == null ? "—" : m.percent ? `${(v * 100).toFixed(1)}%` : `${+v.toFixed(m.key === "cost_usd" ? 4 : 2)}${m.unit ?? ""}`;

/** Shares of 100%, so every bar has the same full length. */
function Meters({ items }: { items: { label: string; value: number | null }[] }) {
  return (
    <Stack spacing={1.75}>{items.map((m) => (
      <Box key={m.label}>
        <Stack direction="row" sx={{ mb: 0.5 }}><Typography variant="body2" sx={{ flex: 1 }}>{m.label}</Typography><Typography variant="body2" sx={{ fontWeight: 600 }}>{m.value == null ? "—" : `${(m.value * 100).toFixed(1)}%`}</Typography></Stack>
        <LinearProgress variant="determinate" value={(m.value ?? 0) * 100} aria-label={m.label} sx={{ height: 8, borderRadius: 999 }} />
      </Box>))}
    </Stack>
  );
}

export default function Evaluation() {
  const runs = useApi<EvalRun[]>("/evaluations");
  const list = runs.data ?? [];
  const [a, setA] = useState<string>("");
  const [b, setB] = useState<string>("");
  const runA = list.find((r) => r.id === (a || list[0]?.id));
  const runB = list.find((r) => r.id === (b || list[1]?.id));
  const scores = METRICS.slice(1, 7).map((m) => ({ label: m.label, value: runA?.summary[m.key] ?? null }));
  const detail = useApi<EvalDetail>(runA ? `/evaluations/${runA.id}` : null, { refreshInterval: 0 });
  return (
    <>
      <PageHeader title="Evaluation" subtitle="Are the agents right? Measured on test faults where the true cause is known (make evaluate)" />
      <Problem error={runs.error} />
      {runs.isLoading ? <Loading /> : !list.length ? <Section title="No evaluation yet"><Empty text="Run make evaluate to score the agents on the scenarios in evaluations/scenarios." /></Section> : (
        <>
          <Grid container spacing={2} sx={{ mb: 2 }}>
            <Grid size={{ xs: 12, md: 4 }}>
              <Panel glow eyebrow={model(runA?.model)} title="Right cause found">
                <Stack direction="row" spacing={2.5} sx={{ alignItems: "center" }}>
                  <Ring size={120} value={runA?.summary.root_cause_accuracy} label="Right cause found" />
                  <Typography variant="body2" color="text.secondary">{detail.data ? `${detail.data.results.filter((r) => r.passed).length} of ${detail.data.results.length} test faults passed every check` : "Loading…"}</Typography>
                </Stack>
              </Panel>
            </Grid>
            <Grid size={{ xs: 12, md: 8 }}>
              <Panel eyebrow="Same run" title="Other scores">
                <Box sx={{ display: "grid", columnGap: 4, gridTemplateColumns: { sm: "1fr 1fr" } }}>
                  {[scores.slice(0, 3), scores.slice(3)].map((part, n) => <Box key={n} sx={{ mt: n ? { xs: 1.5, sm: 0 } : 0 }}><Meters items={part} /></Box>)}
                </Box>
              </Panel>
            </Grid>
          </Grid>
          <Grid container spacing={2}>
            <Grid size={12}>
              <Section eyebrow="Two models or two versions side by side" title="Compare runs" action={
                <Stack direction={{ xs: "column", sm: "row" }} spacing={1}>
                  <TextField select size="small" label="Run A" value={runA?.id ?? ""} onChange={(e) => setA(e.target.value)} sx={{ minWidth: 220 }}>
                    {list.map((r) => <MenuItem key={r.id} value={r.id}>{model(r.model)} · {when(r.started_at)}</MenuItem>)}</TextField>
                  <TextField select size="small" label="Run B" value={runB?.id ?? ""} onChange={(e) => setB(e.target.value)} sx={{ minWidth: 220 }}>
                    {list.map((r) => <MenuItem key={r.id} value={r.id}>{model(r.model)} · {when(r.started_at)}</MenuItem>)}</TextField>
                </Stack>}>
                <Box sx={{ overflowX: "auto" }}>
                  <Table size="small">
                    <TableHead><TableRow><TableCell>Metric</TableCell>
                      <TableCell>A: {model(runA?.model)} · prompts {runA?.prompt_version} · agents {runA?.agent_version}</TableCell>
                      <TableCell>B: {runB ? `${model(runB.model)} · prompts ${runB.prompt_version} · agents ${runB.agent_version}` : "—"}</TableCell><TableCell>Change</TableCell></TableRow></TableHead>
                    <TableBody>{METRICS.map((m) => {
                      const va = runA?.summary[m.key];
                      const vb = runB?.summary[m.key];
                      const delta = va != null && vb != null ? va - vb : null;
                      const better = delta == null || delta === 0 ? null : m.lowerIsBetter ? delta < 0 : delta > 0;
                      return (
                        <TableRow key={m.key} hover><TableCell sx={{ fontWeight: 500 }}>{m.label}</TableCell><TableCell>{fmt(m, va)}</TableCell><TableCell>{fmt(m, vb)}</TableCell>
                          <TableCell>{better == null ? "—" : <StatusChip label={`${better ? "A better" : "B better"} (${m.percent ? `${(Math.abs(delta!) * 100).toFixed(1)} pts` : Math.abs(delta!).toFixed(2)})`} tone={better ? "good" : "neutral"} />}</TableCell></TableRow>
                      );
                    })}</TableBody>
                  </Table>
                </Box>
              </Section>
            </Grid>
            <Grid size={12}>
              <Section eyebrow={`Run A · ${when(runA?.started_at)}`} title="Every test fault">
                {!detail.data ? <Loading /> : (
                  <Box sx={{ overflowX: "auto" }}>
                    <Table size="small">
                      <TableHead><TableRow><TableCell>Scenario</TableCell><TableCell>Expected</TableCell><TableCell>Predicted</TableCell><TableCell>Result</TableCell><TableCell>Scores</TableCell></TableRow></TableHead>
                      <TableBody>{detail.data.results.map((r) => (
                        <TableRow key={r.scenario} hover><TableCell sx={{ fontWeight: 500 }}>{r.scenario.replaceAll("_", " ")}</TableCell><TableCell>{r.expected_root_cause.replaceAll("_", " ")}</TableCell><TableCell>{r.predicted_root_cause?.replaceAll("_", " ") ?? "—"}</TableCell>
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
