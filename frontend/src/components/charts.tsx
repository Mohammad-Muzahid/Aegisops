"use client";
// Time-series line chart: thin lines, recessive grid, legend for 2+ series, tooltip on hover.
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useTheme } from "@mui/material";
import { series as palette } from "@/theme/theme";

export interface Series { name: string; points: [number, number][] }

export function TimeChart({ data, unit = "", height = 220, format }: { data: Series[]; unit?: string; height?: number; format?: (v: number) => string }) {
  const t = useTheme();
  const rows: Record<number, Record<string, number>> = {};
  data.forEach((s) => s.points.forEach(([ts, v]) => { (rows[ts] ??= { ts })[s.name] = v; }));
  const flat = Object.values(rows).sort((a, b) => a.ts - b.ts);
  const fmt = format ?? ((v: number) => `${Number.isFinite(v) ? +v.toFixed(2) : v}${unit}`);
  return (
    <ResponsiveContainer width="100%" height={height}>
      <LineChart data={flat} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
        <CartesianGrid stroke={t.palette.divider} vertical={false} />
        <XAxis dataKey="ts" tickFormatter={(v) => new Date(v * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
          stroke={t.palette.text.secondary} fontSize={12} minTickGap={40} />
        <YAxis stroke={t.palette.text.secondary} fontSize={12} width={56} tickFormatter={fmt} />
        <Tooltip labelFormatter={(v) => new Date(Number(v) * 1000).toLocaleTimeString()} formatter={(v) => fmt(Number(v))}
          contentStyle={{ background: t.palette.background.paper, border: `1px solid ${t.palette.divider}`, borderRadius: 8 }} />
        {data.length > 1 && <Legend />}
        {data.map((s, i) => (
          <Line key={s.name} type="monotone" dataKey={s.name} stroke={palette[i % palette.length]} strokeWidth={2} dot={false} isAnimationActive={false} />
        ))}
      </LineChart>
    </ResponsiveContainer>
  );
}
