"use client";
// Time-series line chart: thin lines, recessive grid, legend for 2+ series, tooltip on hover.
import { Area, AreaChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Box, Tooltip as MuiTooltip, Typography, useTheme } from "@mui/material";
import { series } from "@/theme/theme";

const SERVICES = ["api-gateway", "payment-service", "user-service", "notification-service"];

export interface Series { name: string; points: [number, number][] }

export function TimeChart({ data, unit = "", height = 220, format, floor = 0 }: { data: Series[]; unit?: string; height?: number; format?: (v: number) => string; floor?: number }) {
  const t = useTheme();
  const palette = series[t.palette.mode];
  const rows: Record<number, Record<string, number>> = {};
  data.forEach((s) => s.points.forEach(([ts, v]) => { (rows[ts] ??= { ts })[s.name] = v; }));
  const flat = Object.values(rows).sort((a, b) => a.ts - b.ts);
  // a service keeps its colour in every chart, also where another one has no data
  const fixed = data.some((s) => SERVICES.includes(s.name));
  const ink = (name: string, i: number) => palette[(fixed ? Math.max(0, SERVICES.indexOf(name)) : i) % palette.length];
  const fmt = format ?? ((v: number) => `${Number.isFinite(v) ? +v.toFixed(2) : v}${unit}`);
  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={flat} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
        <CartesianGrid stroke={t.palette.divider} vertical={false} strokeDasharray="3 5" />
        <XAxis dataKey="ts" tickFormatter={(v) => new Date(v * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
          tickLine={false} axisLine={{ stroke: t.palette.divider }} tick={{ fill: t.palette.text.secondary }} fontSize={12} minTickGap={40} />
        <YAxis tickLine={false} axisLine={false} tick={{ fill: t.palette.text.secondary }} fontSize={12} width={64} domain={[0, (max: number) => (Number.isFinite(max) && max > floor ? +(max * 1.1).toPrecision(2) : floor || "auto")]} tickFormatter={fmt} />
        <Tooltip labelFormatter={(v) => new Date(Number(v) * 1000).toLocaleTimeString()} formatter={(v) => fmt(Number(v))}
          contentStyle={{ background: t.palette.background.paper, border: `1px solid ${t.palette.divider}`, borderRadius: 10, fontSize: 12 }} />
        {data.length > 1 && <Legend iconType="circle" iconSize={8} formatter={(v) => <span style={{ color: t.palette.text.secondary, fontSize: 12 }}>{v}</span>} />}
        {data.map((s, i) => (
          <Line key={s.name} type="monotone" dataKey={s.name} stroke={ink(s.name, i)} strokeWidth={2} dot={false} isAnimationActive={false} />
        ))}
      </LineChart>
    </ResponsiveContainer>
  );
}

/** Small area sparkline (no axes) with a green fade; tooltip shows the value. */
export function Sparkline({ points, height = 90, format = (v: number) => v.toFixed(1), color }: {
  points: [number, number][]; height?: number; format?: (v: number) => string; color?: string;
}) {
  const t = useTheme();
  const c = color ?? t.palette.primary.main;
  const id = `spark-${c.replace("#", "")}`;
  const rows = points.map(([ts, v]) => ({ ts, v }));
  return (
    <ResponsiveContainer width="100%" height={height}>
      <AreaChart data={rows} margin={{ top: 6, right: 2, bottom: 2, left: 2 }}>
        <defs>
          <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={c} stopOpacity={0.35} />
            <stop offset="100%" stopColor={c} stopOpacity={0} />
          </linearGradient>
        </defs>
        <Tooltip cursor={{ stroke: t.palette.divider }} labelFormatter={(_, p) => (p?.[0] ? new Date(Number(p[0].payload.ts) * 1000).toLocaleTimeString() : "")}
          formatter={(v) => [format(Number(v)), ""]} separator=""
          contentStyle={{ background: t.palette.background.paper, border: `1px solid ${t.palette.divider}`, borderRadius: 10, fontSize: 12 }} />
        <Area type="monotone" dataKey="v" stroke={c} strokeWidth={2} fill={`url(#${id})`} isAnimationActive={false} dot={false} activeDot={{ r: 4, stroke: t.palette.background.paper, strokeWidth: 2 }} />
      </AreaChart>
    </ResponsiveContainer>
  );
}

/** Rounded pill bars (one per label); the highlighted bar is drawn in the brand colour, the rest muted. */
export function PillBars({ data, highlight, height = 120, unit = "" }: { data: { label: string; value: number }[]; highlight?: number; height?: number; unit?: string }) {
  const t = useTheme();
  const max = Math.max(1, ...data.map((d) => d.value));
  const muted = t.palette.mode === "dark" ? "#252d2a" : "#dfe7e3";
  return (
    <Box sx={{ display: "flex", alignItems: "flex-end", gap: 1, height }}>
      {data.map((d, i) => (
        <Box key={d.label} sx={{ flex: 1, display: "flex", flexDirection: "column", alignItems: "center", gap: 0.75, height: "100%", justifyContent: "flex-end" }}>
          <MuiTooltip title={`${d.label}: ${d.value}${unit}`}>
            <Box sx={{ width: "100%", maxWidth: 22, borderRadius: 999, minHeight: 10,
              height: `${Math.max(12, (d.value / max) * 100)}%`, bgcolor: i === highlight ? "primary.main" : muted,
              boxShadow: i === highlight ? `0 0 16px ${t.palette.primary.main}55` : "none", transition: "height .3s" }} />
          </MuiTooltip>
          <Typography variant="caption" color={i === highlight ? "text.primary" : "text.secondary"} sx={{ fontSize: 11, fontWeight: i === highlight ? 600 : 400 }}>{d.label}</Typography>
        </Box>
      ))}
    </Box>
  );
}

/** Ring gauge for a 0–1 share, value in the centre. */
export function Ring({ value, size = 132, label, sub, text, color }: { value: number | null | undefined; size?: number; label?: string; sub?: string; text?: string; color?: string }) {
  const t = useTheme();
  const stroke = Math.max(8, Math.round(size / 11));
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const v = Math.max(0, Math.min(1, value ?? 0));
  const ink = color ?? t.palette.primary.main;
  const track = t.palette.mode === "dark" ? "#222a27" : "#e3ebe7";
  return (
    <Box sx={{ position: "relative", width: size, height: size, flexShrink: 0 }} role="img" aria-label={`${label ?? ""} ${text ?? (value == null ? "not available" : `${Math.round(v * 100)}%`)}`}>
      <svg width={size} height={size} style={{ transform: "rotate(-90deg)" }}>
        <circle cx={size / 2} cy={size / 2} r={r} stroke={track} strokeWidth={stroke} fill="none" />
        {value != null && (
          <circle cx={size / 2} cy={size / 2} r={r} stroke={ink} strokeWidth={stroke} fill="none" strokeLinecap="round"
            strokeDasharray={`${c * v} ${c}`} style={{ filter: `drop-shadow(0 0 6px ${ink}66)`, transition: "stroke-dasharray .4s" }} />
        )}
      </svg>
      <Box sx={{ position: "absolute", inset: 0, display: "grid", placeItems: "center", textAlign: "center" }}>
        <Box>
          <Typography sx={{ fontWeight: 650, fontSize: size / 5, lineHeight: 1 }}>{text ?? (value == null ? "—" : `${Math.round(v * 100)}%`)}</Typography>
          {sub && <Typography variant="caption" color="text.secondary">{sub}</Typography>}
        </Box>
      </Box>
    </Box>
  );
}

/** Ranked horizontal bars with the value written at the end: one measure, one colour. */
export function HBars({ data, format = (v: number) => v.toLocaleString(), color }: { data: { label: string; value: number; note?: string }[]; format?: (v: number) => string; color?: string }) {
  const t = useTheme();
  const max = Math.max(1e-9, ...data.map((d) => d.value));
  return (
    <Box sx={{ display: "grid", gap: 1.5 }}>
      {data.map((d) => (
        <MuiTooltip key={d.label} title={d.note ?? `${d.label}: ${format(d.value)}`} placement="top-end">
          <Box>
            <Box sx={{ display: "flex", gap: 1, mb: 0.5 }}>
              <Typography variant="body2" sx={{ flex: 1, minWidth: 0 }} noWrap>{d.label}</Typography>
              <Typography variant="body2" sx={{ fontWeight: 600 }}>{format(d.value)}</Typography>
            </Box>
            <Box sx={{ height: 8, borderRadius: 999, bgcolor: t.palette.mode === "dark" ? "#222a27" : "#e3ebe7" }}>
              <Box sx={{ height: "100%", width: `${(d.value / max) * 100}%`, minWidth: d.value > 0 ? 8 : 0, borderRadius: 999, bgcolor: color ?? "primary.main", transition: "width .3s" }} />
            </Box>
          </Box>
        </MuiTooltip>
      ))}
    </Box>
  );
}
