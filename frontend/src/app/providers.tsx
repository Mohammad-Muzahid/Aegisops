"use client";
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { AppRouterCacheProvider } from "@mui/material-nextjs/v15-appRouter";
import { CssBaseline, ThemeProvider, useMediaQuery, type PaletteMode } from "@mui/material";
import { SWRConfig } from "swr";
import { makeTheme } from "@/theme/theme";

const ModeContext = createContext<{ mode: PaletteMode; toggle: () => void }>({ mode: "light", toggle: () => {} });
export const useColorMode = () => useContext(ModeContext);

export default function Providers({ children }: { children: ReactNode }) {
  const prefersDark = useMediaQuery("(prefers-color-scheme: dark)");
  const [chosen, setChosen] = useState<PaletteMode | null>(null);
  useEffect(() => {
    try {
      const saved = window.localStorage.getItem("aegisops.mode");
      if (saved === "light" || saved === "dark") setChosen(saved);
    } catch {
      /* storage blocked: follow the system setting */
    }
  }, []);
  const mode: PaletteMode = chosen ?? (prefersDark ? "dark" : "light");
  const value = useMemo(
    () => ({
      mode,
      toggle: () => {
        const next = mode === "dark" ? "light" : "dark";
        setChosen(next);
        try {
          window.localStorage.setItem("aegisops.mode", next);
        } catch {
          /* ignore */
        }
      },
    }),
    [mode],
  );
  return (
    <AppRouterCacheProvider>
      <ModeContext.Provider value={value}>
        <ThemeProvider theme={makeTheme(mode)}>
          <CssBaseline />
          <SWRConfig value={{ refreshInterval: 5000, shouldRetryOnError: false }}>{children}</SWRConfig>
        </ThemeProvider>
      </ModeContext.Provider>
    </AppRouterCacheProvider>
  );
}
