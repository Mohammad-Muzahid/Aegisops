"use client";
// Approvals: every fix waits here for a signed-in person; past decisions below.
import Link from "next/link";
import { useState } from "react";
import { Box, Grid, Link as MuiLink, Stack, Table, TableBody, TableCell, TableHead, TableRow, Typography } from "@mui/material";
import ShieldIcon from "@mui/icons-material/VerifiedUserOutlined";
import { useApi } from "@/hooks/useApi";
import ApprovalCard from "@/features/ApprovalCard";
import { Empty, Kpi, Loading, PageHeader, Panel, PillFilter, Problem, Section, StatusChip, statusTone, when } from "@/components/ui";
import type { Approval } from "@/types/api";

export default function Approvals() {
  const all = useApi<Approval[]>("/approvals");
  const [show, setShow] = useState("all");
  const rows = [...(all.data ?? [])].reverse();
  const pending = rows.filter((a) => a.status === "pending");
  const count = (s: string) => rows.filter((a) => a.status === s).length;
  const past = rows.filter((a) => a.status !== "pending" && (show === "all" || a.status === show));
  return (
    <>
      <PageHeader title="Approvals" subtitle="Nothing is changed in any system until you approve it here" />
      <Problem error={all.error} />
      <Grid container spacing={2} sx={{ mb: 2 }}>
        <Grid size={{ xs: 6, md: 3 }}><Kpi label="Waiting for you" value={all.data ? pending.length : "—"} tone={pending.length ? "serious" : "good"} /></Grid>
        <Grid size={{ xs: 6, md: 3 }}><Kpi label="Approved" value={all.data ? count("approved") : "—"} /></Grid>
        <Grid size={{ xs: 6, md: 3 }}><Kpi label="Rejected" value={all.data ? count("rejected") : "—"} /></Grid>
        <Grid size={{ xs: 6, md: 3 }}><Kpi label="Expired" value={all.data ? count("expired") : "—"} hint="not answered in time" /></Grid>
      </Grid>
      <Grid container spacing={2}>
        <Grid size={{ xs: 12, lg: 8 }}>
          <Section glow eyebrow="Needs your decision" title="Waiting for approval">
            {all.isLoading ? <Loading /> : !pending.length ? <Empty text="Nothing is waiting. You will see a number next to Approvals in the menu when something is." /> : (
              <Stack spacing={1.5}>{pending.map((a) => <ApprovalCard key={a.id} approval={a} showIncident onDone={() => all.mutate()} />)}</Stack>
            )}
          </Section>
        </Grid>
        <Grid size={{ xs: 12, lg: 4 }}>
          <Panel eyebrow="How you stay in control" title="The rules">
            <Stack spacing={1.75}>
              {["Agents can look at anything they need, but cannot change anything.",
                "A fix runs only after you press Approve here.",
                "Only the exact steps shown can run, once each. A different step or target is refused.",
                "An unanswered request expires, and the fix does not run."].map((r) => (
                <Stack key={r} direction="row" spacing={1.25}>
                  <ShieldIcon sx={{ fontSize: 18, color: "primary.main", mt: 0.2 }} />
                  <Typography variant="body2">{r}</Typography>
                </Stack>
              ))}
            </Stack>
          </Panel>
        </Grid>
        <Grid size={12}>
          <Section eyebrow="Newest first" title="Past decisions" action={
            <PillFilter label="Filter decisions" value={show} onChange={setShow} options={["all", "approved", "rejected", "expired"].map((v) => ({ value: v, label: v[0].toUpperCase() + v.slice(1) }))} />}>
            {!past.length ? <Empty text="No decisions to show." /> : (
              <Box sx={{ overflowX: "auto" }}>
                <Table size="small">
                  <TableHead><TableRow><TableCell>Incident</TableCell><TableCell>Action</TableCell><TableCell>Risk</TableCell><TableCell>Decision</TableCell><TableCell>By</TableCell><TableCell>Note</TableCell><TableCell>Asked</TableCell></TableRow></TableHead>
                  <TableBody>{past.map((a) => (
                    <TableRow key={a.id} hover>
                      <TableCell sx={{ whiteSpace: "nowrap", fontWeight: 600 }}><MuiLink component={Link} href={`/incidents/${a.incident_id}`} underline="hover">{a.incident_id}</MuiLink></TableCell>
                      <TableCell sx={{ minWidth: 220 }}>{a.action.replaceAll("_", " ")}</TableCell><TableCell>{a.risk}</TableCell>
                      <TableCell><StatusChip label={a.status} tone={statusTone[a.status] ?? "neutral"} /></TableCell>
                      <TableCell>{a.decided_by ?? "—"}</TableCell><TableCell sx={{ maxWidth: 260 }}>{a.decision_note ?? "—"}</TableCell>
                      <TableCell sx={{ whiteSpace: "nowrap" }}>{when(a.requested_at)}</TableCell>
                    </TableRow>))}
                  </TableBody>
                </Table>
              </Box>
            )}
          </Section>
        </Grid>
      </Grid>
    </>
  );
}
