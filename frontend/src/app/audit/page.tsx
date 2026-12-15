"use client";
import { useState } from "react";
import { Box, Pagination, Table, TableBody, TableCell, TableHead, TableRow, Typography } from "@mui/material";
import { useApi } from "@/hooks/useApi";
import { Empty, Loading, PageHeader, PillFilter, Problem, Section, StatusChip, when } from "@/components/ui";
import type { AuditEntry, Page } from "@/types/api";

const SIZE = 50;

function Details({ value }: { value: Record<string, unknown> }) {
  const parts = Object.entries(value).filter(([, v]) => v != null && v !== "");
  if (!parts.length) return <>—</>;
  return (
    <Box sx={{ display: "flex", flexWrap: "wrap", columnGap: 1.5, rowGap: 0.25, maxWidth: 560 }}>
      {parts.map(([k, v]) => (
        <Typography key={k} variant="body2" sx={{ fontSize: 12.5, overflowWrap: "anywhere" }}>
          <Box component="span" sx={{ color: "text.secondary" }}>{k.replaceAll("_", " ")}</Box> {typeof v === "object" ? JSON.stringify(v) : String(v)}
        </Typography>
      ))}
    </Box>
  );
}

export default function Audit() {
  const [page, setPage] = useState(1);
  const [kind, setKind] = useState("all");
  const { data, error, isLoading } = useApi<Page<AuditEntry>>(`/audit?limit=${SIZE}&offset=${(page - 1) * SIZE}`);
  const rows = (data?.items ?? []).filter((a) => kind === "all" || a.actor_kind === kind);
  return (
    <>
      <PageHeader title="Audit trail" subtitle="Every action by a person or an agent. Entries cannot be changed or deleted." />
      <Box><Section eyebrow="Newest first" title={`${(data?.total ?? 0).toLocaleString()} entries`} action={
        <PillFilter label="Who did it" value={kind} onChange={setKind} options={[{ value: "all", label: "Everyone" }, { value: "user", label: "People" }, { value: "agent", label: "Agents" }, { value: "system", label: "System" }]} />}>
        <Problem error={error} />
        {isLoading ? <Loading rows={10} /> : (
          <Box sx={{ overflowX: "auto" }}>
            <Table size="small">
              <TableHead><TableRow><TableCell>Time</TableCell><TableCell>Actor</TableCell><TableCell>Action</TableCell><TableCell>Target</TableCell><TableCell>Details</TableCell></TableRow></TableHead>
              <TableBody>{rows.map((a) => (
                <TableRow key={a.id} hover>
                  <TableCell sx={{ whiteSpace: "nowrap" }}>{when(a.at)}</TableCell>
                  <TableCell><StatusChip label={`${a.actor_kind}: ${a.actor}`} tone={a.actor_kind === "agent" ? "warning" : a.actor_kind === "system" ? "neutral" : "good"} /></TableCell>
                  <TableCell sx={{ fontWeight: 500, whiteSpace: "nowrap" }}>{a.action}</TableCell><TableCell>{a.target ?? "—"}</TableCell>
                  <TableCell><Details value={a.details} /></TableCell>
                </TableRow>))}
              </TableBody>
            </Table>
          </Box>
        )}
        {!isLoading && !rows.length && <Empty text="Nothing from this group on this page of the list." />}
        {data && data.total > SIZE && <Pagination color="primary" sx={{ mt: 2 }} count={Math.ceil(data.total / SIZE)} page={page} onChange={(_, p) => setPage(p)} />}
      </Section></Box>
    </>
  );
}
