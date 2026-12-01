"use client";
// Small shared building blocks: page header, KPI tile, section card, status and statement chips, empty and error states.
import type { ReactNode } from "react";
import { Alert, Box, Card, CardContent, Chip, LinearProgress, Skeleton, Stack, Tooltip, Typography, useTheme } from "@mui/material";
import CheckIcon from "@mui/icons-material/CheckCircleOutline";
import WarnIcon from "@mui/icons-material/WarningAmberOutlined";
import ErrorIcon from "@mui/icons-material/ErrorOutline";
import InfoIcon from "@mui/icons-material/InfoOutlined";
import { status as tokens } from "@/theme/theme";
import type { StatementKind } from "@/types/api";

export function PageHeader({ title, subtitle, action }: { title: string; subtitle?: string; action?: ReactNode }) {
  return (
    <Stack direction={{ xs: "column", sm: "row" }} spacing={1} sx={{ mb: 3, alignItems: { sm: "center" } }}>
      <Box sx={{ flex: 1 }}>
        <Typography variant="h5">{title}</Typography>
        {subtitle && <Typography color="text.secondary">{subtitle}</Typography>}
      </Box>
      {action}
    </Stack>
  );
}

export function Section({ title, action, children, dense }: { title: string; action?: ReactNode; children: ReactNode; dense?: boolean }) {
  return (
    <Card>
      <CardContent sx={{ p: dense ? 1.5 : 2.5, "&:last-child": { pb: dense ? 1.5 : 2.5 } }}>
        <Stack direction="row" sx={{ mb: 1.5, alignItems: "center" }}>
          <Typography variant="overline" color="text.secondary" sx={{ flex: 1 }}>{title}</Typography>
          {action}
        </Stack>
        {children}
      </CardContent>
    </Card>
  );
}

export function Kpi({ label, value, hint, tone }: { label: string; value: ReactNode; hint?: string; tone?: Tone }) {
  return (
    <Card sx={{ height: "100%" }}>
      <CardContent>
        <Typography variant="overline" color="text.secondary">{label}</Typography>
        <Stack direction="row" spacing={1} sx={{ alignItems: "center" }}>
          {tone && <ToneIcon tone={tone} />}
          <Typography variant="h4" sx={{ fontWeight: 650 }}>{value}</Typography>
        </Stack>
        {hint && <Typography variant="body2" color="text.secondary">{hint}</Typography>}
      </CardContent>
    </Card>
  );
}

export type Tone = "good" | "warning" | "serious" | "critical" | "neutral";

export function ToneIcon({ tone }: { tone: Tone }) {
  const color = useToneColor(tone);
  const Icon = tone === "good" ? CheckIcon : tone === "critical" || tone === "serious" ? ErrorIcon : tone === "warning" ? WarnIcon : InfoIcon;
  return <Icon sx={{ color }} fontSize="small" />;
}

export function useToneColor(tone: Tone) {
  const t = useTheme();
  return tokens[tone][t.palette.mode];
}

/** Status shown with icon + text, never colour alone. */
export function StatusChip({ label, tone }: { label: string; tone: Tone }) {
  const color = useToneColor(tone);
  return <Chip size="small" icon={<ToneIcon tone={tone} />} label={label.replaceAll("_", " ")} variant="outlined"
    sx={{ borderColor: color, color: "text.primary", "& .MuiChip-icon": { color } }} />;
}

export const severityTone: Record<string, Tone> = { low: "neutral", medium: "warning", high: "serious", critical: "critical" };
export const statusTone: Record<string, Tone> = {
  open: "warning", investigating: "warning", awaiting_approval: "serious", executing: "warning", validating: "warning",
  resolved: "good", failed: "critical", cancelled: "neutral", pending: "serious", approved: "good", rejected: "neutral",
  queued: "neutral", running: "warning", finished: "good", error: "critical",
};

const KIND_HELP: Record<StatementKind, string> = {
  fact: "Measured or read from a system of record",
  observation: "Seen in logs, metrics or traces, not yet explained",
  inference: "Concluded from several observations",
  hypothesis: "Possible explanation, not confirmed",
  recommendation: "Proposed action",
};

export function KindChip({ kind }: { kind: StatementKind }) {
  const tone: Tone = kind === "fact" ? "good" : kind === "inference" ? "warning" : kind === "hypothesis" ? "serious" : "neutral";
  return (
    <Tooltip title={KIND_HELP[kind]}>
      <span><StatusChip label={kind.toUpperCase()} tone={tone} /></span>
    </Tooltip>
  );
}

export function Confidence({ value }: { value: number | null | undefined }) {
  if (value == null) return <Typography color="text.secondary">—</Typography>;
  const pct = Math.round(value * 100);
  return (
    <Stack spacing={0.5} sx={{ minWidth: 120 }}>
      <Typography variant="body2">{pct}%</Typography>
      <LinearProgress variant="determinate" value={pct} sx={{ height: 6, borderRadius: 3 }} />
    </Stack>
  );
}

export function Loading({ rows = 3 }: { rows?: number }) {
  return <Stack spacing={1}>{Array.from({ length: rows }).map((_, i) => <Skeleton key={i} height={28} />)}</Stack>;
}

export function Problem({ error }: { error: unknown }) {
  if (!error) return null;
  return <Alert severity="warning">{error instanceof Error ? error.message : String(error)}</Alert>;
}

export function Empty({ text }: { text: string }) {
  return <Typography color="text.secondary" sx={{ py: 2 }}>{text}</Typography>;
}

export const when = (iso: string | null | undefined) => (iso ? new Date(iso).toLocaleString() : "—");
export const pct = (v: number | null | undefined, digits = 1) => (v == null ? "—" : `${(v * 100).toFixed(digits)}%`);
