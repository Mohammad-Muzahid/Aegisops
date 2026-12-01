"use client";
import Link from "next/link";
import { useState } from "react";
import { useRouter } from "next/navigation";
import {
  Alert, Box, Button, Dialog, DialogActions, DialogContent, DialogTitle, Link as MuiLink, MenuItem, Stack, Table, TableBody,
  TableCell, TableHead, TableRow, TextField,
} from "@mui/material";
import AddIcon from "@mui/icons-material/Add";
import { useApi } from "@/hooks/useApi";
import { post } from "@/services/api";
import { Confidence, Empty, Loading, PageHeader, Problem, Section, StatusChip, severityTone, statusTone, when } from "@/components/ui";
import type { Incident, Page } from "@/types/api";

const STATUSES = ["", "open", "investigating", "awaiting_approval", "executing", "validating", "resolved", "failed", "cancelled"];

export default function Incidents() {
  const [status, setStatus] = useState("");
  const { data, error, isLoading, mutate } = useApi<Page<Incident>>(`/incidents?limit=100${status ? `&status=${status}` : ""}`);
  const [open, setOpen] = useState(false);
  return (
    <>
      <PageHeader title="Incidents" subtitle="Every incident, its severity, status and root cause"
        action={<Button variant="contained" startIcon={<AddIcon />} onClick={() => setOpen(true)}>Report an incident</Button>} />
      <Section title={`${data?.total ?? 0} incidents`} action={
        <TextField select size="small" label="Status" value={status} onChange={(e) => setStatus(e.target.value)} sx={{ minWidth: 180 }}>
          {STATUSES.map((s) => <MenuItem key={s} value={s}>{s ? s.replaceAll("_", " ") : "All"}</MenuItem>)}
        </TextField>}>
        <Problem error={error} />
        {isLoading ? <Loading rows={6} /> : !data?.items.length ? <Empty text="No incidents." /> : (
          <Box sx={{ overflowX: "auto" }}>
            <Table size="small">
              <TableHead><TableRow><TableCell>ID</TableCell><TableCell>Title</TableCell><TableCell>Severity</TableCell><TableCell>Status</TableCell>
                <TableCell>Root cause</TableCell><TableCell>Confidence</TableCell><TableCell>Created</TableCell></TableRow></TableHead>
              <TableBody>
                {data.items.map((i) => (
                  <TableRow key={i.id} hover>
                    <TableCell><MuiLink component={Link} href={`/incidents/${i.id}`}>{i.id}</MuiLink></TableCell>
                    <TableCell sx={{ maxWidth: 320 }}>{i.title}</TableCell>
                    <TableCell><StatusChip label={i.severity} tone={severityTone[i.severity]} /></TableCell>
                    <TableCell><StatusChip label={i.status} tone={statusTone[i.status]} /></TableCell>
                    <TableCell>{i.root_cause?.replaceAll("_", " ") ?? "—"}</TableCell>
                    <TableCell><Confidence value={i.confidence} /></TableCell>
                    <TableCell>{when(i.created_at)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </Box>
        )}
      </Section>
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
