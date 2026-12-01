"use client";
import Link from "next/link";
import { useState } from "react";
import { Alert, Button, Link as MuiLink, Stack, Table, TableBody, TableCell, TableHead, TableRow, Box } from "@mui/material";
import { useApi } from "@/hooks/useApi";
import { post } from "@/services/api";
import { Empty, Loading, PageHeader, Problem, Section, StatusChip, statusTone, when } from "@/components/ui";
import type { Approval } from "@/types/api";

export default function Approvals() {
  const pending = useApi<Approval[]>("/approvals?status=pending");
  const all = useApi<Approval[]>("/approvals");
  const [err, setErr] = useState<string | null>(null);
  async function decide(a: Approval, ok: boolean) {
    setErr(null);
    try {
      await post(`/approvals/${a.id}/${ok ? "approve" : "reject"}`, {});
      pending.mutate();
      all.mutate();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    }
  }
  return (
    <>
      <PageHeader title="Approvals" subtitle="Risky actions wait here for a person. Only approvers can decide, never on their own request." />
      {err && <Alert severity="error" sx={{ mb: 2 }}>{err}</Alert>}
      <Stack spacing={2}>
        <Section title="Waiting for a decision">
          <Problem error={pending.error} />
          {pending.isLoading ? <Loading /> : !pending.data?.length ? <Empty text="Nothing is waiting." /> : pending.data.map((a) => (
            <Alert key={a.id} severity="warning" sx={{ mb: 1 }} action={
              <Stack direction="row" spacing={1}><Button color="success" variant="contained" size="small" onClick={() => decide(a, true)}>Approve</Button>
                <Button color="inherit" size="small" onClick={() => decide(a, false)}>Reject</Button></Stack>}>
              <MuiLink component={Link} href={`/incidents/${a.incident_id}`}>{a.incident_id}</MuiLink>: {a.action} — risk {a.risk}. {a.reason}
            </Alert>
          ))}
        </Section>
        <Section title="History">
          <Box sx={{ overflowX: "auto" }}>
            <Table size="small">
              <TableHead><TableRow><TableCell>Incident</TableCell><TableCell>Action</TableCell><TableCell>Risk</TableCell><TableCell>Status</TableCell><TableCell>Requested</TableCell><TableCell>Decided by</TableCell></TableRow></TableHead>
              <TableBody>{(all.data ?? []).map((a) => (
                <TableRow key={a.id}>
                  <TableCell><MuiLink component={Link} href={`/incidents/${a.incident_id}`}>{a.incident_id}</MuiLink></TableCell>
                  <TableCell>{a.action}</TableCell><TableCell>{a.risk}</TableCell>
                  <TableCell><StatusChip label={a.status} tone={statusTone[a.status]} /></TableCell>
                  <TableCell>{when(a.requested_at)}</TableCell><TableCell>{a.decided_by ?? "—"}</TableCell>
                </TableRow>))}
              </TableBody>
            </Table>
          </Box>
        </Section>
      </Stack>
    </>
  );
}
