"use client";
import Link from "next/link";
import { useState } from "react";
import { useRouter } from "next/navigation";
import {
  Alert, Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, Grid, Link as MuiLink, Stack, Table, TableBody,
  TableCell, TableHead, TableRow, TextField, Typography,
} from "@mui/material";
import AddIcon from "@mui/icons-material/Add";
import ArrowIcon from "@mui/icons-material/ArrowOutward";
import { useApi } from "@/hooks/useApi";
import { post } from "@/services/api";
import { Confidence, Empty, Loading, NotchButton, PageHeader, Panel, PillFilter, Problem, Section, StatusChip, severityTone, statusTone, when } from "@/components/ui";
import { HBars, Ring } from "@/components/charts";
import type { Incident, Page } from "@/types/api";

const GROUPS: { value: string; label: string; has: (s: string) => boolean }[] = [
  { value: "all", label: "All", has: () => true },
  { value: "active", label: "Active", has: (s) => !["resolved", "failed", "cancelled"].includes(s) },
  { value: "awaiting_approval", label: "Awaiting approval", has: (s) => s === "awaiting_approval" },
  { value: "resolved", label: "Resolved", has: (s) => s === "resolved" },
  { value: "failed", label: "Failed", has: (s) => s === "failed" },
  { value: "cancelled", label: "Cancelled", has: (s) => s === "cancelled" },
];

export default function Incidents() {
  const [group, setGroup] = useState("all");
  const [find, setFind] = useState("");
  const { data, error, isLoading, mutate } = useApi<Page<Incident>>("/incidents?limit=200");
  const [open, setOpen] = useState(false);
  const all = data?.items ?? [];
  const n = (v: string) => all.filter((i) => GROUPS.find((g) => g.value === v)!.has(i.status)).length;
  const words = find.trim().toLowerCase();
  const rows = all.filter((i) => GROUPS.find((g) => g.value === group)!.has(i.status)
    && (!words || `${i.id} ${i.title} ${i.root_cause ?? ""} ${i.affected_services.join(" ")}`.toLowerCase().includes(words)));
  const causes = Object.entries(all.reduce<Record<string, number>>((m, i) => (i.root_cause ? { ...m, [i.root_cause]: (m[i.root_cause] ?? 0) + 1 } : m), {}))
    .map(([label, value]) => ({ label: label.replaceAll("_", " "), value })).sort((a, b) => b.value - a.value).slice(0, 4);
  return (
    <>
      <PageHeader title="Incidents" subtitle="Every fault found or reported, what caused it and where it stands"
        action={<Button variant="contained" startIcon={<AddIcon />} onClick={() => setOpen(true)}>Report an incident</Button>} />
      <Problem error={error} />
      <Grid container spacing={2} sx={{ mb: 2 }}>
        <Grid size={{ xs: 12, sm: 6, lg: 3 }}>
          <Panel glow eyebrow="Right now" title="Active incidents">
            <Typography sx={{ fontSize: 48, fontWeight: 650, letterSpacing: -2, lineHeight: 1 }}>{data ? n("active") : "—"}</Typography>
            <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>of {data?.total ?? "—"} in total</Typography>
          </Panel>
        </Grid>
        <Grid size={{ xs: 12, sm: 6, lg: 3 }}>
          <Panel eyebrow="Needs you" title="Awaiting approval" actions={<NotchButton title="Approvals" href="/approvals" dot={n("awaiting_approval") > 0}><ArrowIcon fontSize="small" /></NotchButton>}>
            <Typography sx={{ fontSize: 48, fontWeight: 650, letterSpacing: -2, lineHeight: 1 }}>{data ? n("awaiting_approval") : "—"}</Typography>
            <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>nothing runs until you decide</Typography>
          </Panel>
        </Grid>
        <Grid size={{ xs: 12, sm: 6, lg: 3 }}>
          <Panel eyebrow="All time" title="Resolved">
            <Stack direction="row" spacing={2} sx={{ alignItems: "center" }}>
              <Ring size={84} value={all.length ? n("resolved") / all.length : null} label="Resolved share" />
              <Typography variant="body2" color="text.secondary"><b>{n("resolved")}</b> resolved, {n("failed")} failed, {n("cancelled")} cancelled</Typography>
            </Stack>
          </Panel>
        </Grid>
        <Grid size={{ xs: 12, sm: 6, lg: 3 }}>
          <Panel eyebrow="All time" title="Most common causes">
            {causes.length ? <HBars data={causes} /> : <Empty text="No cause found yet." />}
          </Panel>
        </Grid>
      </Grid>
      <Box><Section title={`${rows.length} shown`} eyebrow="Newest first" action={
        <TextField size="small" placeholder="Search…" aria-label="Search incidents" value={find} onChange={(e) => setFind(e.target.value)} sx={{ minWidth: 220 }} />}>
        <Box sx={{ mb: 2 }}><PillFilter label="Filter by status" value={group} onChange={setGroup} options={GROUPS.map((g) => ({ value: g.value, label: g.label, count: n(g.value) }))} /></Box>
        {isLoading ? <Loading rows={6} /> : !rows.length ? <Empty text="No incidents match." /> : (
          <Box sx={{ overflowX: "auto" }}>
            <Table size="small">
              <TableHead><TableRow><TableCell>ID</TableCell><TableCell>Title</TableCell><TableCell>Severity</TableCell><TableCell>Status</TableCell>
                <TableCell>Root cause</TableCell><TableCell>Confidence</TableCell><TableCell>Created</TableCell></TableRow></TableHead>
              <TableBody>
                {rows.map((i) => (
                  <TableRow key={i.id} hover>
                    <TableCell sx={{ whiteSpace: "nowrap", fontWeight: 600 }}><MuiLink component={Link} href={`/incidents/${i.id}`} underline="hover">{i.id}</MuiLink></TableCell>
                    <TableCell sx={{ minWidth: 220, maxWidth: 340 }}>{i.title}</TableCell>
                    <TableCell><StatusChip label={i.severity} tone={severityTone[i.severity]} /></TableCell>
                    <TableCell><StatusChip label={i.status} tone={statusTone[i.status]} /></TableCell>
                    <TableCell sx={{ minWidth: 140 }}>{i.root_cause?.replaceAll("_", " ") ?? "—"}</TableCell>
                    <TableCell><Confidence value={i.confidence} /></TableCell>
                    <TableCell sx={{ whiteSpace: "nowrap" }}>{when(i.created_at)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </Box>
        )}
      </Section></Box>
      <NewIncident open={open} onClose={() => setOpen(false)} onCreated={() => mutate()} />
    </>
  );
}

function NewIncident({ open, onClose, onCreated }: { open: boolean; onClose: () => void; onCreated: () => void }) {
  const router = useRouter();
  const [form, setForm] = useState({ title: "Investigate why the payment API is failing", description: "", services: "payment-service" });
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function submit(investigate: boolean) {
    setBusy(true);
    setErr(null);
    try {
      const inc = await post<Incident>("/incidents", {
        title: form.title, description: form.description || form.title,
        affected_services: form.services.split(",").map((s) => s.trim()).filter(Boolean),
      });
      if (investigate) await post(`/incidents/${inc.id}/investigate`);
      onCreated();
      onClose();
      router.push(`/incidents/${inc.id}`);
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Dialog open={open} onClose={onClose} fullWidth maxWidth="sm">
      <DialogTitle>Report an incident</DialogTitle>
      <DialogContent>
        <Stack spacing={2} sx={{ mt: 1 }}>
          {err && <Alert severity="error">{err}</Alert>}
          <TextField label="What is wrong?" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} required />
          <TextField label="Details" multiline minRows={3} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })}
            helperText="Severity is worked out from the words unless you are sure." />
          <TextField label="Affected services (comma separated)" value={form.services} onChange={(e) => setForm({ ...form, services: e.target.value })} />
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button disabled={busy || form.title.length < 3} onClick={() => submit(false)}>Create</Button>
        <Button variant="contained" disabled={busy || form.title.length < 3} onClick={() => submit(true)}>Create and investigate</Button>
      </DialogActions>
    </Dialog>
  );
}
