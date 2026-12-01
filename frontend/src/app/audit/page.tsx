"use client";
import { useState } from "react";
import { Box, Pagination, Table, TableBody, TableCell, TableHead, TableRow, Typography } from "@mui/material";
import { useApi } from "@/hooks/useApi";
import { Loading, PageHeader, Problem, Section, StatusChip, when } from "@/components/ui";
import type { AuditEntry, Page } from "@/types/api";

const SIZE = 50;

export default function Audit() {
  const [page, setPage] = useState(1);
  const { data, error, isLoading } = useApi<Page<AuditEntry>>(`/audit?limit=${SIZE}&offset=${(page - 1) * SIZE}`);
  return (
    <>
      <PageHeader title="Audit" subtitle="Every user action, agent tool call, approval, execution and decision. Append-only." />
      <Section title={`${data?.total ?? 0} entries`}>
        <Problem error={error} />
        {isLoading ? <Loading rows={10} /> : (
          <Box sx={{ overflowX: "auto" }}>
            <Table size="small">
              <TableHead><TableRow><TableCell>Time</TableCell><TableCell>Actor</TableCell><TableCell>Action</TableCell><TableCell>Target</TableCell><TableCell>Details</TableCell></TableRow></TableHead>
              <TableBody>{(data?.items ?? []).map((a) => (
                <TableRow key={a.id}>
                  <TableCell sx={{ whiteSpace: "nowrap" }}>{when(a.at)}</TableCell>
                  <TableCell><StatusChip label={`${a.actor_kind}: ${a.actor}`} tone={a.actor_kind === "agent" ? "warning" : a.actor_kind === "system" ? "neutral" : "good"} /></TableCell>
                  <TableCell>{a.action}</TableCell><TableCell>{a.target ?? "—"}</TableCell>
                  <TableCell><Typography variant="body2" sx={{ fontFamily: "monospace", fontSize: 12, maxWidth: 520, overflowWrap: "anywhere" }}>{JSON.stringify(a.details)}</Typography></TableCell>
                </TableRow>))}
              </TableBody>
            </Table>
          </Box>
        )}
        {data && data.total > SIZE && <Pagination sx={{ mt: 2 }} count={Math.ceil(data.total / SIZE)} page={page} onChange={(_, p) => setPage(p)} />}
      </Section>
    </>
  );
}
