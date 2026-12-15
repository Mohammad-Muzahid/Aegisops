"use client";
// One fix waiting for a person: what will be done, why, the risk, how to undo it, and the two answers.
import Link from "next/link";
import { useState } from "react";
import { Alert, Box, Button, Chip, Link as MuiLink, Stack, TextField, Typography } from "@mui/material";
import { post } from "@/services/api";
import { Fact, Row, StatusChip, when, type Tone } from "@/components/ui";
import type { Approval } from "@/types/api";

const riskTone: Record<string, Tone> = { low: "good", medium: "warning", high: "serious", critical: "critical" };

export default function ApprovalCard({ approval: a, onDone, showIncident }: { approval: Approval; onDone: () => void; showIncident?: boolean }) {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function decide(ok: boolean) {
    setErr(null);
    setBusy(true);
    try {
      await post(`/approvals/${a.id}/${ok ? "approve" : "reject"}`, { note: note || null });
      onDone();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Row sx={{ p: 2.25 }}>
      <Stack spacing={2}>
        <Stack direction="row" sx={{ alignItems: "center", flexWrap: "wrap", gap: 1 }}>
          {showIncident && <MuiLink component={Link} href={`/incidents/${a.incident_id}`} sx={{ fontWeight: 650 }} underline="hover">{a.incident_id}</MuiLink>}
          <StatusChip label={`${a.risk} risk`} tone={riskTone[a.risk] ?? "neutral"} />
          <Typography variant="caption" color="text.secondary">Asked {when(a.requested_at)}</Typography>
        </Stack>
        {a.params.steps?.length ? (
          <Stack spacing={1}>
            {a.params.steps.map((s, n) => (
              <Stack key={n} direction="row" spacing={1.5} sx={{ alignItems: "flex-start" }}>
                <Box sx={{ width: 24, height: 24, borderRadius: "50%", bgcolor: "action.selected", color: "primary.main", display: "grid", placeItems: "center", fontSize: 12, fontWeight: 700, flexShrink: 0 }}>{n + 1}</Box>
                <Box sx={{ minWidth: 0 }}>
                  <Typography sx={{ fontWeight: 600 }}>{s.description}</Typography>
                  <Typography variant="caption" color="text.secondary">{s.action.replaceAll("_", " ")} on {s.target}</Typography>
                </Box>
              </Stack>
            ))}
          </Stack>
        ) : <Typography sx={{ fontWeight: 600 }}>{a.action}</Typography>}
        <Box sx={{ display: "grid", gap: 2, gridTemplateColumns: { sm: "1fr 1fr" } }}>
          <Fact label="Why">{a.reason}</Fact>
          <Fact label="How to undo it">{a.rollback ?? "Not given"}</Fact>
        </Box>
        {err && <Alert severity="error">{err}</Alert>}
        <Stack direction={{ xs: "column", sm: "row" }} spacing={1}>
          <TextField size="small" label="Note (optional)" value={note} onChange={(e) => setNote(e.target.value)} sx={{ flex: 1 }} />
          <Button variant="contained" disabled={busy} onClick={() => decide(true)}>Approve</Button>
          <Button variant="outlined" color="inherit" disabled={busy} onClick={() => decide(false)} sx={{ borderColor: "divider" }}>Reject</Button>
        </Stack>
        <Typography variant="caption" color="text.secondary">
          Only these exact steps can run, once each, after you approve. <Chip size="small" variant="outlined" label={a.id} sx={{ ml: 0.5, height: 20, borderColor: "divider" }} />
        </Typography>
      </Stack>
    </Row>
  );
}
