"use client";
// Automation & AI: switch automatic investigations on or off, choose how often to check, choose the AI model.
import Link from "next/link";
import { useEffect, useState } from "react";
import {
  Alert, Box, Button, Chip, CircularProgress, Grid, Link as MuiLink, ListSubheader, MenuItem, Stack, Switch, TextField, Typography,
} from "@mui/material";
import PlayIcon from "@mui/icons-material/PlayArrowOutlined";
import { useApi } from "@/hooks/useApi";
import { api, post } from "@/services/api";
import { Loading, PageHeader, Panel, Problem, StatusChip, when } from "@/components/ui";
import { scheduleError } from "@/features/schedule";
import type { AiModel, Automation, AutomationUnit } from "@/types/api";

const UNITS: AutomationUnit[] = ["seconds", "minutes", "hours", "days"];
const KINDS = { free: "Free", subscription: "Subscription", key: "API key (pay per use)" } as const;
const message = (e: unknown) => (e instanceof Error ? e.message : String(e));

function AutomaticInvestigations() {
  const { data, error, mutate } = useApi<Automation>("/automation");
  const [draft, setDraft] = useState<{ every: string; unit: AutomationUnit } | null>(null);
  const [busy, setBusy] = useState<"save" | "run" | null>(null);
  const [err, setErr] = useState<string | null>(null);
  if (!data) return error ? <Problem error={error} /> : <Loading />;
  const every = draft?.every ?? String(data.every);
  const unit = draft?.unit ?? data.unit;
  const invalid = scheduleError(every, unit);
  const changed = every !== String(data.every) || unit !== data.unit;

  async function act(kind: "save" | "run", call: () => Promise<Automation>) {
    setBusy(kind);
    setErr(null);
    try {
      await mutate(await call(), { revalidate: false });
      if (kind === "save") setDraft(null);
    } catch (e) {
      setErr(message(e));
    } finally {
      setBusy(null);
    }
  }
  const save = (enabled: boolean) => act("save", () => api<Automation>("/automation", {
    method: "PUT", body: JSON.stringify(invalid ? { enabled, every: data.every, unit: data.unit } : { enabled, every: Number(every), unit }),
  }));
  const r = data.last_result;

  return (
    <Stack spacing={2.5}>
      <Stack direction="row" spacing={2} sx={{ alignItems: "center" }}>
        <Switch checked={data.enabled} disabled={busy !== null} onChange={(e) => save(e.target.checked)}
          slotProps={{ input: { "aria-label": "Automatic investigations" } }} />
        <Box>
          <Typography sx={{ fontWeight: 600 }}>{data.enabled ? "On" : "Off"}</Typography>
          <Typography variant="body2" color="text.secondary">
            {data.enabled ? "Faults are found and investigated without anyone clicking." : "Investigations start only when a person clicks."}
          </Typography>
        </Box>
      </Stack>
      <Stack direction="row" spacing={1.5} sx={{ alignItems: "flex-start", flexWrap: "wrap", rowGap: 1.5 }}>
        <TextField size="small" type="number" label="Check every" value={every} error={Boolean(invalid)} helperText={invalid ?? " "}
          onChange={(e) => setDraft({ every: e.target.value, unit })} slotProps={{ htmlInput: { min: 1 } }} sx={{ width: 150 }} />
        <TextField size="small" select label="Unit" value={unit} sx={{ width: 140 }}
          onChange={(e) => setDraft({ every, unit: e.target.value as AutomationUnit })}>
          {UNITS.map((u) => <MenuItem key={u} value={u}>{u}</MenuItem>)}
        </TextField>
        <Button variant="contained" disabled={!changed || Boolean(invalid) || busy !== null} onClick={() => save(data.enabled)} sx={{ height: 40 }}>Save time</Button>
        <Button variant="outlined" disabled={busy !== null} onClick={() => act("run", () => post<Automation>("/automation/run"))} sx={{ height: 40 }}
          startIcon={busy === "run" ? <CircularProgress size={16} /> : <PlayIcon />}>Check now</Button>
      </Stack>
      {err && <Alert severity="error">{err}</Alert>}
      <Grid container spacing={2}>
        {[["Last check", when(data.last_run_at)], ["Next check", data.enabled ? when(data.next_run_at) : "Switched off"],
          ["Services checked", r ? String(r.checked) : "—"]].map(([k, v]) => (
          <Grid key={k} size={{ xs: 12, sm: 4 }}>
            <Typography variant="caption" color="text.secondary">{k}</Typography>
            <Typography sx={{ fontWeight: 600 }}>{v}</Typography>
          </Grid>
        ))}
      </Grid>
      {r?.error && <Alert severity="warning">{r.error}</Alert>}
      {r && !r.error && r.problems.length === 0 && <Alert severity="success">The last check found no faults.</Alert>}
      {r?.problems.map((p) => (
        <Alert key={p.service} severity="warning">
          <b>{p.service}</b>: {p.what}. {p.note === "opened" ? "Investigation started: " : p.note === "already open" ? "Already being handled: " : "Handled in the last 30 minutes: "}
          <MuiLink component={Link} href={`/incidents/${p.incident_id}`}>{p.incident_id}</MuiLink>
        </Alert>
      ))}
      <Typography variant="body2" color="text.secondary">
        A check only compares measurements with fixed limits, so it is free at any interval. The AI starts only when a fault is found, and every fix still waits for your approval.
      </Typography>
    </Stack>
  );
}

function AiModelPicker() {
  const { data, error, mutate } = useApi<AiModel>("/ai-model", { refreshInterval: 15000 });
  const [pick, setPick] = useState<{ connection: string; model: string } | null>(null);
  const [busy, setBusy] = useState<"save" | "test" | "connect" | null>(null);
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null);
  useEffect(() => setNote(null), [pick]);
  if (!data) return error ? <Problem error={error} /> : <Loading />;
  const connection = pick?.connection ?? data.current.connection;
  const row = data.connections.find((c) => c.id === connection);
  const model = pick?.model ?? data.current.model;
  const changed = !data.saved || connection !== data.current.connection || model !== data.current.model;

  async function act(kind: "save" | "test" | "connect", run: () => Promise<{ ok: boolean; text: string }>) {
    setBusy(kind);
    setNote(null);
    try {
      setNote(await run());
    } catch (e) {
      setNote({ ok: false, text: message(e) });
    } finally {
      setBusy(null);
    }
  }
  const save = () => act("save", async () => {
    await mutate(await api<AiModel>("/ai-model", { method: "PUT", body: JSON.stringify({ connection, model }) }), { revalidate: false });
    return { ok: true, text: "Saved. New investigations use this model." };
  });
  const test = () => act("test", async () => {
    const t = await post<{ ok: boolean; ms: number; answer: string }>("/ai-model/test");
    return { ok: t.ok, text: t.ok ? `It answered in ${(t.ms / 1000).toFixed(1)} s: ${t.answer}` : t.answer };
  });
  const connect = () => act("connect", async () => {
    await post(`/ai-model/${connection}/connect`);
    return { ok: true, text: "The sign-in page is opening in your browser. This page updates by itself after you sign in." };
  });

  return (
    <Stack spacing={2.5}>
      <TextField select size="small" label="Connection" value={connection} sx={{ maxWidth: 420 }}
        onChange={(e) => setPick({ connection: e.target.value, model: data.connections.find((c) => c.id === e.target.value)?.models[0] ?? "" })}>
        {(Object.keys(KINDS) as (keyof typeof KINDS)[]).flatMap((k) => [
          <ListSubheader key={k} sx={{ bgcolor: "transparent" }}>{KINDS[k]}</ListSubheader>,
          ...data.connections.filter((c) => c.kind === k).map((c) => (
            <MenuItem key={c.id} value={c.id}>{c.name}{c.ready ? "" : " · not connected"}</MenuItem>
          )),
        ])}
      </TextField>
      {connection !== "rules" && (row?.models.length ? (
        <TextField select size="small" label="Model" value={row.models.includes(model) ? model : ""} sx={{ maxWidth: 420 }}
          onChange={(e) => setPick({ connection, model: e.target.value })}>
          {row.models.map((m) => <MenuItem key={m} value={m}>{m === "default" ? "Default for your plan" : m}</MenuItem>)}
        </TextField>
      ) : row?.kind === "key" ? (
        <TextField size="small" label="Model name" value={model} helperText="The exact model name from your provider account" sx={{ maxWidth: 420 }}
          onChange={(e) => setPick({ connection, model: e.target.value })} />
      ) : null)}
      {row && (
        <Stack direction="row" spacing={1.5} sx={{ alignItems: "center" }}>
          <StatusChip label={row.ready ? "ready" : "not connected"} tone={row.ready ? "good" : "warning"} />
          <Typography variant="body2" color="text.secondary">{row.detail}</Typography>
        </Stack>
      )}
      {row && row.kind !== "free" && (
        <Typography variant="body2" color="text.secondary">With this choice, incident details and log lines are sent to the AI provider.</Typography>
      )}
      <Stack direction="row" spacing={1.5} sx={{ flexWrap: "wrap", rowGap: 1 }}>
        {row?.can_connect && <Button variant="contained" disabled={busy !== null} onClick={connect}>Connect</Button>}
        <Button variant={row?.can_connect ? "outlined" : "contained"} disabled={!changed || !row?.ready || !model || busy !== null} onClick={save}>Use this model</Button>
        <Button variant="outlined" disabled={changed || busy !== null} onClick={test} startIcon={busy === "test" ? <CircularProgress size={16} /> : undefined}>Test</Button>
      </Stack>
      {note && <Alert severity={note.ok ? "success" : "error"}>{note.text}</Alert>}
    </Stack>
  );
}

export default function AutomationPage() {
  const ai = useApi<AiModel>("/ai-model", { refreshInterval: 15000 });
  const current = ai.data?.connections.find((c) => c.id === ai.data?.current.connection);
  return (
    <>
      <PageHeader title="Automation & AI" subtitle="When AegisOps looks for faults, and which AI explains them"
        action={current && <Chip variant="outlined" sx={{ borderColor: "divider" }} label={`AI in use: ${current.name}`} />} />
      <Grid container spacing={2}>
        <Grid size={{ xs: 12, lg: 6 }}><Panel glow eyebrow="Schedule" title="Automatic investigations"><AutomaticInvestigations /></Panel></Grid>
        <Grid size={{ xs: 12, lg: 6 }}><Panel eyebrow="Optional" title="AI model"><AiModelPicker /></Panel></Grid>
      </Grid>
    </>
  );
}
