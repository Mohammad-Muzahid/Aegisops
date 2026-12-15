"use client";
import { Box, useTheme } from "@mui/material";

/** Decorative glowing shape for the hero panel (pure SVG, original artwork). */
export default function Orb({ sx }: { sx?: object }) {
  const t = useTheme();
  const g = t.palette.primary.main;
  return (
    <Box aria-hidden sx={{ display: { xs: "none", md: "block" }, position: "absolute", right: { xs: -40, md: 24 }, top: { xs: 30, md: 0 }, width: 200, height: 200, opacity: t.palette.mode === "dark" ? 1 : 0.85, pointerEvents: "none",
      "@keyframes spin": { to: { transform: "rotate(360deg)" } }, animation: "spin 40s linear infinite", "@media (prefers-reduced-motion: reduce)": { animation: "none" }, ...sx }}>
      <svg viewBox="0 0 200 200" width="100%" height="100%">
        <defs>
          <radialGradient id="orb-core" cx="50%" cy="50%" r="50%">
            <stop offset="0%" stopColor={g} stopOpacity="0.55" />
            <stop offset="70%" stopColor={g} stopOpacity="0.05" />
            <stop offset="100%" stopColor={g} stopOpacity="0" />
          </radialGradient>
          <linearGradient id="orb-line" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#d9ffe9" />
            <stop offset="55%" stopColor={g} />
            <stop offset="100%" stopColor={g} stopOpacity="0.1" />
          </linearGradient>
        </defs>
        <circle cx="100" cy="100" r="70" fill="url(#orb-core)" />
        {Array.from({ length: 14 }).map((_, i) => (
          <ellipse key={i} cx="100" cy="100" rx={72 - i * 1.6} ry={26 + i * 2.4} fill="none" stroke="url(#orb-line)" strokeWidth="0.9"
            strokeOpacity={0.25 + i * 0.045} transform={`rotate(${i * 12.8} 100 100)`} />
        ))}
      </svg>
    </Box>
  );
}
