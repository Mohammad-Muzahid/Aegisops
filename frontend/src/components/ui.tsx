"use client";
// Small shared building blocks: page header, KPI tile, section card, status and statement chips, empty and error states.
import type { ReactNode } from "react";
import NextLink from "next/link";
import { Alert, Badge, Box, Card, CardContent, Chip, IconButton, LinearProgress, Skeleton, Stack, Tooltip, Typography, alpha, useTheme } from "@mui/material";
import HomeIcon from "@mui/icons-material/HomeOutlined";
import ChevronIcon from "@mui/icons-material/ChevronRight";
import CheckIcon from "@mui/icons-material/CheckCircleOutline";
import WarnIcon from "@mui/icons-material/WarningAmberOutlined";
import ErrorIcon from "@mui/icons-material/ErrorOutline";
import InfoIcon from "@mui/icons-material/InfoOutlined";
import { status as tokens } from "@/theme/theme";
import type { StatementKind } from "@/types/api";

export function PageHeader({ title, subtitle, action, crumb }: { title: string; subtitle?: string; action?: ReactNode; crumb?: string }) {
  return (
    <Box sx={{ mb: 3 }}>
      <Stack direction="row" spacing={0.75} sx={{ alignItems: "center", color: "text.secondary", mb: 1.25 }}>
        <HomeIcon sx={{ fontSize: 16 }} />
        <ChevronIcon sx={{ fontSize: 16 }} />
        <Typography variant="body2" color="text.primary" sx={{ fontWeight: 500 }}>{crumb ?? title}</Typography>
      </Stack>
      <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5} sx={{ alignItems: { sm: "flex-end" } }}>
        <Box sx={{ flex: 1 }}>
          <Typography variant="h4" component="h1" sx={{ fontSize: { xs: 26, md: 32 } }}>{title}</Typography>
          {subtitle && <Typography color="text.secondary" sx={{ mt: 0.5 }}>{subtitle}</Typography>}
        </Box>
        {action}
      </Stack>
    </Box>
  );
}

/**
 * Panel with a notched top-right corner that holds round action buttons (the signature card of this design).
 * The notch is cut from the canvas colour, with inverted corners drawn by radial gradients.
 */
export function Panel({ eyebrow, title, actions, children, sx, glow }: {
  eyebrow?: string; title?: ReactNode; actions?: ReactNode; children: ReactNode; sx?: object; glow?: boolean;
}) {
  const t = useTheme();
  const canvas = t.palette.background.default;
  const R = 18;
  return (
    <Box sx={{ position: "relative", height: "100%" }}>
      <Card sx={{ height: "100%", position: "relative", overflow: "hidden", border: 0,
        boxShadow: t.palette.mode === "dark" ? "inset 0 1px 0 rgba(255,255,255,0.04)" : "0 1px 2px rgba(16,40,30,0.06), 0 8px 24px rgba(16,40,30,0.05)",
        ...(glow ? { background: `radial-gradient(420px 220px at 85% 0%, ${alpha(t.palette.primary.main, t.palette.mode === "dark" ? 0.14 : 0.1)}, transparent 70%), ${t.palette.background.paper}` } : {}),
        ...sx }}>
        <CardContent sx={{ p: 2.75, "&:last-child": { pb: 2.75 }, height: "100%", display: "flex", flexDirection: "column" }}>
          {(eyebrow || title) && (
            <Box sx={{ mb: 2, pr: actions ? 12 : 0 }}>
              {eyebrow && <Typography variant="caption" color="text.secondary" sx={{ display: "block" }}>{eyebrow}</Typography>}
              {title && <Typography sx={{ fontWeight: 600, fontSize: 15 }}>{title}</Typography>}
            </Box>
          )}
          <Box sx={{ flex: 1, minHeight: 0 }}>{children}</Box>
        </CardContent>
      </Card>
      {actions && (
        <Stack direction="row" spacing={0.75} sx={{ position: "absolute", top: -1, right: -1, p: 0.9, pl: 1.1, pb: 1.1, bgcolor: canvas,
          borderBottomLeftRadius: 22, zIndex: 1,
          "&::before, &::after": { content: '""', position: "absolute", width: R, height: R,
            background: `radial-gradient(circle at 0 100%, transparent ${R - 0.5}px, ${canvas} ${R}px)` },
          "&::before": { left: -R + 1, top: 0 },
          "&::after": { right: 0, bottom: -R + 1 } }}>
          {actions}
        </Stack>
      )}
    </Box>
  );
}

/** Round icon button for a panel notch: a real link or action, with a tooltip. */
export function NotchButton({ title, href, onClick, children, dot }: { title: string; href?: string; onClick?: () => void; children: ReactNode; dot?: boolean }) {
  const t = useTheme();
  const btn = (
    <IconButton aria-label={title} onClick={onClick} {...(href ? { component: NextLink, href } : {})}
      sx={{ width: 36, height: 36, bgcolor: t.palette.mode === "dark" ? "#1a201e" : "#f1f5f3", border: 1, borderColor: "divider",
        "&:hover": { bgcolor: alpha(t.palette.primary.main, 0.14), color: "primary.main" } }}>
      <Badge color="primary" variant="dot" invisible={!dot}>{children}</Badge>
    </IconButton>
  );
  return <Tooltip title={title}>{btn}</Tooltip>;
}

/** Up/down change line: arrow + value + context, coloured green for good direction. */
export function Delta({ text, good, up = good, note }: { text: string; good: boolean; up?: boolean; note?: string }) {
  const t = useTheme();
  const c = good ? t.palette.primary.main : tokens.serious[t.palette.mode];
  return (
    <Stack direction="row" spacing={0.5} sx={{ alignItems: "center" }}>
      <Typography variant="body2" sx={{ color: c, fontWeight: 600 }}>{up ? "↗" : "↘"} {text}</Typography>
      {note && <Typography variant="body2" color="text.secondary">{note}</Typography>}
    </Stack>
  );
}

/** Panel with wide controls (a filter, a select) in its header; round buttons go in the notch. */
export function Section({ title, eyebrow, action, notch, children, glow }: {
  title: string; eyebrow?: string; action?: ReactNode; notch?: ReactNode; children: ReactNode; glow?: boolean;
}) {
  return (
    <Panel glow={glow} actions={notch}>
      <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5} sx={{ mb: 2, pr: notch ? 7 : 0, alignItems: { sm: "center" } }}>
        <Box sx={{ flex: 1, minWidth: 0 }}>
          {eyebrow && <Typography variant="caption" color="text.secondary" sx={{ display: "block" }}>{eyebrow}</Typography>}
          <Typography component="h2" sx={{ fontWeight: 600, fontSize: 15 }}>{title}</Typography>
        </Box>
        {action}
      </Stack>
      {children}
    </Panel>
  );
}

/** One headline number: label, value, context; the icon disc carries the state when there is one. */
export function Kpi({ label, value, hint, tone, icon }: { label: string; value: ReactNode; hint?: string; tone?: Tone; icon?: ReactNode }) {
  const t = useTheme();
  const color = tone ? tokens[tone][t.palette.mode] : t.palette.primary.main;
  return (
    <Panel sx={{ "& .MuiCardContent-root": { p: 2.25 } }}>
      <Stack direction="row" sx={{ alignItems: "center", gap: 1, minHeight: 34 }}>
        <Typography variant="body2" color="text.secondary" sx={{ flex: 1, minWidth: 0 }}>{label}</Typography>
        {(icon || tone) && (
          <Box sx={{ width: 34, height: 34, borderRadius: "50%", display: "grid", placeItems: "center", flexShrink: 0, color,
            bgcolor: alpha(color, 0.12), "& svg": { fontSize: 18 } }}>{icon ?? <ToneIcon tone={tone!} />}</Box>
        )}
      </Stack>
      <Typography sx={{ fontSize: { xs: 26, md: 30 }, fontWeight: 650, letterSpacing: -0.8, lineHeight: 1.15, mt: 0.5, overflowWrap: "anywhere" }}>{value}</Typography>
      {hint && <Typography variant="caption" color="text.secondary">{hint}</Typography>}
    </Panel>
  );
}

/** Small label above a value, for fact lists inside a panel. */
export function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <Box sx={{ minWidth: 0 }}>
      <Typography variant="caption" color="text.secondary">{label}</Typography>
      <Box sx={{ fontWeight: 600, fontSize: 14, overflowWrap: "anywhere" }}>{children}</Box>
    </Box>
  );
}

/** Raised row inside a panel: one item of a list. */
export function Row({ children, sx }: { children: ReactNode; sx?: object }) {
  const t = useTheme();
  return (
    <Box sx={{ p: 1.5, borderRadius: "16px", border: 1, borderColor: "divider", bgcolor: t.palette.mode === "dark" ? "#151a18" : "#f7faf8", ...sx }}>{children}</Box>
  );
}

/** Pill-shaped filter: one choice out of a few, always visible. */
export function PillFilter({ options, value, onChange, label }: {
  options: { value: string; label: string; count?: number }[]; value: string; onChange: (v: string) => void; label: string;
}) {
  return (
    <Stack direction="row" role="group" aria-label={label} sx={{ flexWrap: "wrap", gap: 0.75 }}>
      {options.map((o) => (
        <Chip key={o.value} clickable onClick={() => onChange(o.value)} aria-pressed={o.value === value}
          label={o.count == null ? o.label : `${o.label} ${o.count}`} color={o.value === value ? "primary" : "default"}
          variant={o.value === value ? "filled" : "outlined"} sx={{ borderColor: "divider" }} />
      ))}
    </Stack>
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
  return <Alert severity="warning" sx={{ mb: 2 }}>{error instanceof Error ? error.message : String(error)}</Alert>;
}

export function Empty({ text }: { text: string }) {
  return <Typography color="text.secondary" sx={{ py: 2 }}>{text}</Typography>;
}

export const when = (iso: string | null | undefined) => (iso ? new Date(iso).toLocaleString() : "—");
export const pct = (v: number | null | undefined, digits = 1) => (v == null ? "—" : `${(v * 100).toFixed(digits)}%`);
