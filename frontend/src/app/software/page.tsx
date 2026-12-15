"use client";
// Software intelligence: repository, architecture, dependency graph, commits, impact analysis, test impact.
import { useMemo, useState } from "react";
import { Background, Controls, MarkerType, Position, ReactFlow, type Edge, type Node } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { Alert, Box, Button, Chip, Grid, MenuItem, Stack, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography, useTheme } from "@mui/material";
import { useTool } from "@/hooks/useApi";
import { tool } from "@/services/api";
import { HBars } from "@/components/charts";
import { Empty, Loading, PageHeader, Problem, Section, StatusChip, when } from "@/components/ui";

const REPOS = [
  { value: "backend", label: "AegisOps backend" },
  { value: "mcp", label: "AegisOps MCP server" },
  { value: "data/sim-repo", label: "Simulated payments app" },
];
interface Arch { modules: number; test_modules: number; most_depended_on: { module: string; imported_by: number }[]; import_cycles: string[][]; endpoints: { name: string; route: string; file: string }[] }
interface Impact { symbol: { name: string; file: string }; direct_callers: { name: string }[]; indirect_callers: { name: string }[]; affected_endpoints: { route: string }[];
  affected_modules: string[]; affected_tests: string[]; security_implications: string[]; recommended_validation: string[]; risk: string; limits: string; ambiguous?: boolean; candidates?: { name: string }[] }

function DependencyGraph({ repo }: { repo: string }) {
  // package-level view: modules are grouped into their package so the architecture stays readable
  const t = useTheme();
  const { data, error, isLoading } = useTool<{ nodes: string[]; edges: { from: string; to: string }[] }>("import_graph", { repo });
  const { nodes, edges } = useMemo(() => {
    const pkg = (m: string) => {
      const parts = m.split(".");
      return parts.length > 2 ? parts.slice(0, 2).join(".") : parts[0];
    };
    const prod = (data?.nodes ?? []).filter((n) => !n.startsWith("tests") && !n.includes(".tests"));
    const counts = new Map<string, number>();
    prod.forEach((m) => counts.set(pkg(m), (counts.get(pkg(m)) ?? 0) + 1));
    const weights = new Map<string, number>();
    (data?.edges ?? []).forEach((e) => {
      const a = pkg(e.from), b = pkg(e.to);
      if (a !== b && counts.has(a) && counts.has(b)) weights.set(`${a}>${b}`, (weights.get(`${a}>${b}`) ?? 0) + 1);
    });
    // layers: packages nobody imports on the left, the most depended-on on the right
    const inbound = new Map<string, number>();
    weights.forEach((_, k) => { const b = k.split(">")[1]; inbound.set(b, (inbound.get(b) ?? 0) + 1); });
    const names = [...counts.keys()].sort((a, b) => (inbound.get(a) ?? 0) - (inbound.get(b) ?? 0) || a.localeCompare(b));
    const perCol = Math.ceil(names.length / 4) || 1;
    const nodes: Node[] = names.map((id, i) => ({
      id, position: { x: Math.floor(i / perCol) * 260, y: (i % perCol) * 70 },
      data: { label: `${id.split(".").slice(-1)[0]} (${counts.get(id)})` }, sourcePosition: Position.Right, targetPosition: Position.Left,
      style: { fontSize: 12, width: 190, background: t.palette.background.paper, color: t.palette.text.primary, border: `1px solid ${t.palette.divider}`, borderRadius: 999, padding: "8px 12px" },
    }));
    const edges: Edge[] = [...weights.entries()].map(([k, w]) => {
      const [a, b] = k.split(">");
      return { id: k, source: a, target: b, label: w > 1 ? String(w) : undefined, markerEnd: { type: MarkerType.ArrowClosed },
        style: { stroke: t.palette.text.secondary, opacity: 0.5, strokeWidth: Math.min(1 + w / 3, 3) } };
    });
    return { nodes, edges };
  }, [data, t]);
  if (error) return <Problem error={error} />;
  if (isLoading) return <Loading />;
  return <div style={{ height: 440 }}><ReactFlow nodes={nodes} edges={edges} fitView colorMode={t.palette.mode} style={{ background: "transparent" }} zoomOnScroll={false} proOptions={{ hideAttribution: true }}><Background gap={24} color={t.palette.divider} /><Controls showInteractive={false} /></ReactFlow></div>;
}

export default function Software() {
  const [repo, setRepo] = useState("backend");
  const structure = useTool<{ files: number; languages: Record<string, number>; key_files: string[] }>("repo_structure", { repo });
  const arch = useTool<Arch>("architecture", { repo });
  const commits = useTool<{ short: string; subject: string; author: string; date: string; added: number; deleted: number }[]>("git_recent_commits", { repo, limit: 10 });
  const deps = useTool<{ name: string; version: string; ecosystem: string; spec: string }[]>("dependencies", { repo });
  const [symbol, setSymbol] = useState("");
  const [impact, setImpact] = useState<Impact | null>(null);
  const [err, setErr] = useState<string | null>(null);
  async function analyse() {
    setErr(null);
    setImpact(null);
    try {
      setImpact(await tool<Impact>("impact_analysis", { repo, symbol }));
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    }
  }
  return (
    <>
      <PageHeader title="Software intelligence" subtitle="Structure, architecture, dependencies, history and the impact of a change"
        action={<TextField select size="small" label="Project" value={repo} onChange={(e) => { setRepo(e.target.value); setImpact(null); }} sx={{ minWidth: 240 }}>
          {REPOS.map((r) => <MenuItem key={r.value} value={r.value}>{r.label}</MenuItem>)}</TextField>} />
      <Grid container spacing={2}>
        <Grid size={12}>
          <Section glow eyebrow="Impact check" title="What could break if I change…">
            <Stack direction={{ xs: "column", sm: "row" }} spacing={1}>
              <TextField size="small" label="Function, method or class" placeholder="e.g. classify_severity or IncidentService.transition" value={symbol}
                onChange={(e) => setSymbol(e.target.value)} onKeyDown={(e) => e.key === "Enter" && symbol && analyse()} sx={{ flex: 1 }} />
              <Button variant="contained" disabled={!symbol} onClick={analyse}>Analyse impact</Button>
            </Stack>
            {err && <Alert severity="warning" sx={{ mt: 2 }}>{err}</Alert>}
            {impact?.ambiguous && <Alert severity="info" sx={{ mt: 2 }}>Several matches: {impact.candidates?.map((c) => c.name).join(", ")}. Use the qualified name.</Alert>}
            {impact && !impact.ambiguous && (
              <Grid container spacing={2} sx={{ mt: 1 }}>
                <Grid size={{ xs: 12, md: 4 }}>
                  <Typography variant="overline" color="text.secondary">Symbol</Typography>
                  <Typography>{impact.symbol.name}</Typography>
                  <Stack direction="row" spacing={1} sx={{ my: 1 }}><StatusChip label={`risk ${impact.risk}`} tone={impact.risk === "high" ? "serious" : impact.risk === "medium" ? "warning" : "good"} /></Stack>
                  <Typography variant="overline" color="text.secondary">Callers</Typography>
                  {impact.direct_callers.map((c) => <Typography key={c.name} variant="body2">direct: {c.name}</Typography>)}
                  {impact.indirect_callers.map((c) => <Typography key={c.name} variant="body2" color="text.secondary">indirect: {c.name}</Typography>)}
                </Grid>
                <Grid size={{ xs: 12, md: 4 }}>
                  <Typography variant="overline" color="text.secondary">Endpoints</Typography>
                  {impact.affected_endpoints.length ? impact.affected_endpoints.map((e) => <Chip key={e.route} label={e.route} size="small" sx={{ m: 0.25 }} />) : <Typography variant="body2">none</Typography>}
                  <Typography variant="overline" color="text.secondary" display="block" sx={{ mt: 1 }}>Tests</Typography>
                  {impact.affected_tests.map((f) => <Typography key={f} variant="body2">{f}</Typography>)}
                </Grid>
                <Grid size={{ xs: 12, md: 4 }}>
                  <Typography variant="overline" color="text.secondary">Security</Typography>
                  {impact.security_implications.length ? impact.security_implications.map((s) => <Typography key={s} variant="body2">{s}</Typography>) : <Typography variant="body2">none found</Typography>}
                  <Typography variant="overline" color="text.secondary" display="block" sx={{ mt: 1 }}>Validate with</Typography>
                  {impact.recommended_validation.map((s) => <Typography key={s} variant="body2">{s}</Typography>)}
                </Grid>
                <Grid size={12}><Typography variant="caption" color="text.secondary">{impact.limits}</Typography></Grid>
              </Grid>
            )}
          </Section>
        </Grid>
        <Grid size={{ xs: 12, lg: 8 }}><Section eyebrow="An arrow means “uses”; the number counts the links" title="How the packages depend on each other"><DependencyGraph repo={repo} /></Section></Grid>
        <Grid size={{ xs: 12, lg: 4 }}>
          <Section eyebrow="Size and languages" title="Repository">
            {structure.error ? <Problem error={structure.error} /> : !structure.data ? <Loading /> : (
              <Stack spacing={0.5}>
                <Typography sx={{ fontSize: 36, fontWeight: 650, letterSpacing: -1, lineHeight: 1.1 }}>{structure.data.files}<Typography component="span" color="text.secondary" sx={{ ml: 0.75 }}>files</Typography></Typography>
                {arch.data && <Typography variant="body2" color="text.secondary">{arch.data.modules} modules · {arch.data.test_modules} test modules · {arch.data.import_cycles.length} import cycles</Typography>}
                <Box sx={{ py: 1.5 }}><HBars data={Object.entries(structure.data.languages).slice(0, 6).map(([label, value]) => ({ label, value }))} /></Box>
                <Typography variant="caption" color="text.secondary">Key files: {structure.data.key_files.join(", ")}</Typography>
              </Stack>
            )}
          </Section>
        </Grid>
        <Grid size={{ xs: 12, lg: 6 }}>
          <Section eyebrow="Addresses other programs can call" title="HTTP endpoints">
            {!arch.data ? <Loading /> : !arch.data.endpoints.length ? <Empty text="No endpoints found." /> : (
              <Box sx={{ maxHeight: 300, overflow: "auto" }}>{arch.data.endpoints.map((e) => (
                <Stack key={e.name} direction="row" spacing={2} sx={{ py: 0.75, borderBottom: 1, borderColor: "divider" }}>
                  <Typography variant="body2" sx={{ flex: 1, fontFamily: "ui-monospace, monospace", fontSize: 12.5, overflowWrap: "anywhere" }}>{e.route}</Typography>
                  <Typography variant="body2" color="text.secondary">{e.name.split(".").slice(-1)}</Typography>
                </Stack>))}</Box>
            )}
          </Section>
        </Grid>
        <Grid size={{ xs: 12, lg: 6 }}>
          <Section eyebrow="Newest first" title="Recent changes">
            {commits.error ? <Problem error={commits.error} /> : !commits.data ? <Loading /> : (
              <Box sx={{ overflowX: "auto" }}><Table size="small"><TableBody>{commits.data.map((c) => (
                <TableRow key={c.short} hover><TableCell sx={{ fontFamily: "monospace", fontSize: 12 }}>{c.short}</TableCell><TableCell>{c.subject}</TableCell><TableCell sx={{ whiteSpace: "nowrap" }}>+{c.added} −{c.deleted}</TableCell><TableCell sx={{ whiteSpace: "nowrap" }}>{when(c.date)}</TableCell></TableRow>))}
              </TableBody></Table></Box>
            )}
          </Section>
        </Grid>
        <Grid size={12}>
          <Section eyebrow="Outside packages it needs" title="Dependencies">
            {!deps.data ? <Loading /> : (
              <Table size="small"><TableHead><TableRow><TableCell>Package</TableCell><TableCell>Ecosystem</TableCell><TableCell>Declared</TableCell></TableRow></TableHead>
                <TableBody>{deps.data.map((d) => <TableRow key={d.ecosystem + d.name}><TableCell>{d.name}</TableCell><TableCell>{d.ecosystem}</TableCell><TableCell>{d.spec}</TableCell></TableRow>)}</TableBody></Table>
            )}
          </Section>
        </Grid>
      </Grid>
    </>
  );
}
