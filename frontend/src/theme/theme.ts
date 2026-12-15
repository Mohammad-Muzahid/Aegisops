// Colour tokens and the MUI theme. Green brand on a near-black canvas (dark) or soft mint-grey (light).
// Light and dark use their own steps (not an automatic inversion).
import { alpha, createTheme, type PaletteMode } from "@mui/material/styles";

export const status = {
  good: { light: "#15803d", dark: "#4ade80" },
  warning: { light: "#a15c00", dark: "#f0b247" },
  serious: { light: "#c2410c", dark: "#fb8a4c" },
  critical: { light: "#b42318", dark: "#f97066" },
  neutral: { light: "#5b6474", dark: "#9aa4b2" },
} as const;

/** Brand green ramp: accent for marks, highlights and the active navigation item. */
export const brand = { light: "#0f9f5a", dark: "#3ee08f", glowDark: "#1fbf74", deepDark: "#0b3d26" } as const;

/** Surfaces: canvas behind everything, panel fill, raised fill (inputs, notch buttons). */
export const surface = {
  dark: { canvas: "#07090a", panel: "#111514", raised: "#1a201e", line: "#222a27" },
  light: { canvas: "#eef3f0", panel: "#ffffff", raised: "#f1f5f3", line: "#dfe7e3" },
} as const;

// categorical series colours in a fixed order (assigned by entity, never cycled by rank); green first
// both orders pass the colour-blind, contrast and lightness checks on their own panel colour
export const series = {
  dark: ["#22a866", "#3987e5", "#d95926", "#9085e9", "#c98500", "#d55181"],
  light: ["#1aa564", "#2a78d6", "#d95926", "#7a5be0", "#c98500", "#d55181"],
} as const;

export function makeTheme(mode: PaletteMode) {
  const dark = mode === "dark";
  const s = surface[mode];
  const green = dark ? brand.dark : brand.light;
  return createTheme({
    palette: {
      mode,
      primary: { main: green, contrastText: dark ? "#04140b" : "#ffffff" },
      background: { default: s.canvas, paper: s.panel },
      text: { primary: dark ? "#eef3f1" : "#14201b", secondary: dark ? "#8f9a96" : "#5c6964" },
      divider: s.line,
      success: { main: dark ? status.good.dark : status.good.light },
      warning: { main: dark ? status.warning.dark : status.warning.light },
      error: { main: dark ? status.critical.dark : status.critical.light },
      action: { selected: alpha(green, dark ? 0.12 : 0.1), hover: alpha(dark ? "#ffffff" : "#000000", 0.04) },
    },
    shape: { borderRadius: 12 },
    typography: {
      fontFamily: "Inter, ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, sans-serif",
      h4: { fontWeight: 650, letterSpacing: -0.8 },
      h5: { fontWeight: 650, letterSpacing: -0.4 },
      h6: { fontWeight: 600, letterSpacing: -0.2 },
      overline: { letterSpacing: 1, fontWeight: 600, fontSize: 11 },
    },
    components: {
      MuiCssBaseline: {
        styleOverrides: {
          body: {
            backgroundColor: s.canvas,
            backgroundImage: dark
              ? `radial-gradient(1200px 600px at 85% -10%, ${alpha(brand.glowDark, 0.08)}, transparent 60%)`
              : `radial-gradient(1200px 600px at 85% -10%, ${alpha(brand.light, 0.08)}, transparent 60%)`,
            backgroundAttachment: "fixed",
          },
          "*::-webkit-scrollbar": { width: 10, height: 10 },
          "*::-webkit-scrollbar-thumb": { background: s.line, borderRadius: 8 },
        },
      },
      MuiPaper: { defaultProps: { elevation: 0 }, styleOverrides: { root: { backgroundImage: "none" } } },
      MuiCard: {
        styleOverrides: {
          root: {
            borderRadius: 22,
            border: `1px solid ${s.line}`,
            background: dark ? `linear-gradient(180deg, ${alpha("#ffffff", 0.025)}, transparent 40%), ${s.panel}` : s.panel,
          },
        },
      },
      MuiButton: {
        defaultProps: { disableElevation: true },
        styleOverrides: { root: { textTransform: "none", fontWeight: 600, borderRadius: 999 } },
      },
      MuiChip: { styleOverrides: { root: { borderRadius: 999, fontWeight: 500 } } },
      MuiTableCell: {
        styleOverrides: {
          root: { borderColor: s.line, paddingTop: 10, paddingBottom: 10 },
          head: { fontWeight: 600, color: dark ? "#8f9a96" : "#5c6964", fontSize: 12, textTransform: "uppercase", letterSpacing: 0.6, whiteSpace: "nowrap" },
        },
      },
      MuiTableBody: { styleOverrides: { root: { "& tr:last-child > td": { borderBottom: 0 } } } },
      MuiTabs: {
        styleOverrides: {
          root: { minHeight: 40, padding: 4, borderRadius: 999, backgroundColor: s.raised, border: `1px solid ${s.line}`, width: "fit-content", maxWidth: "100%" },
          indicator: { display: "none" },
        },
      },
      MuiTab: {
        styleOverrides: {
          root: { minHeight: 32, padding: "6px 16px", borderRadius: 999, textTransform: "none", fontWeight: 600, "&.Mui-selected": { backgroundColor: green, color: dark ? "#04140b" : "#ffffff" } },
        },
      },
      MuiAlert: { styleOverrides: { root: { borderRadius: 14 } } },
      MuiDialog: { styleOverrides: { paper: { borderRadius: 22, border: `1px solid ${s.line}` } } },
      MuiOutlinedInput: { styleOverrides: { root: { borderRadius: 999, backgroundColor: s.raised }, multiline: { borderRadius: 16 } } },
      MuiLinearProgress: { styleOverrides: { root: { backgroundColor: s.raised }, bar: { borderRadius: 999 } } },
      MuiListItemButton: {
        styleOverrides: {
          root: {
            "&.Mui-selected": { backgroundColor: alpha(green, dark ? 0.12 : 0.1), color: green, "& .MuiListItemIcon-root": { color: green } },
            "&.Mui-selected:hover": { backgroundColor: alpha(green, dark ? 0.18 : 0.14) },
          },
        },
      },
    },
  });
}
