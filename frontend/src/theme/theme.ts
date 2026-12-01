// Colour tokens and the MUI theme. Light and dark use their own steps (not an automatic inversion).
import { createTheme, type PaletteMode } from "@mui/material/styles";

export const status = {
  good: { light: "#1a7f4b", dark: "#4ccb8a" },
  warning: { light: "#a15c00", dark: "#f0b247" },
  serious: { light: "#c2410c", dark: "#fb8a4c" },
  critical: { light: "#b42318", dark: "#f97066" },
  neutral: { light: "#5b6474", dark: "#9aa4b2" },
} as const;

// categorical series colours in a fixed order (assigned by entity, never cycled by rank)
export const series = ["#2f6fe4", "#12a594", "#c2410c", "#8a4fd8", "#c99a06", "#d6407a"];

export function makeTheme(mode: PaletteMode) {
  const dark = mode === "dark";
  return createTheme({
    palette: {
      mode,
      primary: { main: dark ? "#7aa7ff" : "#2f5fd0" },
      background: { default: dark ? "#0e1116" : "#f5f7fa", paper: dark ? "#161b22" : "#ffffff" },
      text: { primary: dark ? "#e6edf3" : "#1c2430", secondary: dark ? "#9aa4b2" : "#5b6474" },
      divider: dark ? "#2a313c" : "#e3e8ef",
      success: { main: dark ? status.good.dark : status.good.light },
      warning: { main: dark ? status.warning.dark : status.warning.light },
      error: { main: dark ? status.critical.dark : status.critical.light },
    },
    shape: { borderRadius: 10 },
    typography: {
      fontFamily: "Inter, system-ui, -apple-system, Segoe UI, Roboto, sans-serif",
      h5: { fontWeight: 650, letterSpacing: -0.2 },
      h6: { fontWeight: 600 },
      overline: { letterSpacing: 0.8, fontWeight: 600 },
    },
    components: {
      MuiPaper: { defaultProps: { elevation: 0 }, styleOverrides: { root: { border: `1px solid ${dark ? "#2a313c" : "#e3e8ef"}` } } },
      MuiButton: { defaultProps: { disableElevation: true }, styleOverrides: { root: { textTransform: "none", fontWeight: 600 } } },
      MuiTableCell: { styleOverrides: { head: { fontWeight: 600 } } },
    },
  });
}
