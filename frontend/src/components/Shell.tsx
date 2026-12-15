"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";
import {
  Autocomplete, Badge, Box, Chip, Drawer, IconButton, InputAdornment, List, ListItemButton, ListItemIcon,
  ListItemText, Stack, TextField, Tooltip, Typography, alpha, useMediaQuery, useTheme,
} from "@mui/material";
import DashboardIcon from "@mui/icons-material/SpaceDashboardOutlined";
import IncidentIcon from "@mui/icons-material/ReportProblemOutlined";
import ApprovalIcon from "@mui/icons-material/HowToRegOutlined";
import AgentIcon from "@mui/icons-material/HubOutlined";
import SystemIcon from "@mui/icons-material/MonitorHeartOutlined";
import CodeIcon from "@mui/icons-material/AccountTreeOutlined";
import SecurityIcon from "@mui/icons-material/ShieldOutlined";
import EvalIcon from "@mui/icons-material/FactCheckOutlined";
import PerfIcon from "@mui/icons-material/SpeedOutlined";
import AutoIcon from "@mui/icons-material/AutoModeOutlined";
import AuditIcon from "@mui/icons-material/HistoryEduOutlined";
import MenuIcon from "@mui/icons-material/Menu";
import SearchIcon from "@mui/icons-material/Search";
import BellIcon from "@mui/icons-material/NotificationsNoneOutlined";
import DarkIcon from "@mui/icons-material/DarkModeOutlined";
import LightIcon from "@mui/icons-material/LightModeOutlined";
import { useColorMode } from "@/app/providers";
import { useApi } from "@/hooks/useApi";
import type { Summary } from "@/types/api";

type NavItem = { href: string; label: string; icon: ReactNode };
const GROUPS: { title: string; items: NavItem[] }[] = [
  { title: "Main", items: [{ href: "/", label: "Command Centre", icon: <DashboardIcon /> }] },
  {
    title: "Operations",
    items: [
      { href: "/incidents", label: "Incidents", icon: <IncidentIcon /> },
      { href: "/approvals", label: "Approvals", icon: <ApprovalIcon /> },
      { href: "/automation", label: "Automation & AI", icon: <AutoIcon /> },
    ],
  },
  {
    title: "Observability",
    items: [
      { href: "/agents", label: "AI agents", icon: <AgentIcon /> },
      { href: "/system", label: "Systems", icon: <SystemIcon /> },
      { href: "/software", label: "Software intelligence", icon: <CodeIcon /> },
      { href: "/performance", label: "Performance", icon: <PerfIcon /> },
    ],
  },
  {
    title: "Governance",
    items: [
      { href: "/security", label: "Security", icon: <SecurityIcon /> },
      { href: "/evaluation", label: "Evaluation", icon: <EvalIcon /> },
      { href: "/audit", label: "Audit trail", icon: <AuditIcon /> },
    ],
  },
];
export const NAV = GROUPS.flatMap((g) => g.items);
const WIDTH = 252;

export function Logo() {
  const t = useTheme();
  return (
    <Stack direction="row" spacing={1.2} sx={{ alignItems: "center" }}>
      <Box sx={{ width: 30, height: 30, borderRadius: "10px", display: "grid", placeItems: "center",
        background: `linear-gradient(135deg, ${t.palette.primary.main}, ${alpha(t.palette.primary.main, 0.35)})`,
        boxShadow: `0 0 18px ${alpha(t.palette.primary.main, 0.35)}` }}>
        <svg width="16" height="16" viewBox="0 0 24 24" aria-hidden><path fill={t.palette.primary.contrastText} d="M12 2 4 5v6c0 5 3.4 9.3 8 11 4.6-1.7 8-6 8-11V5l-8-3Zm-1 14-4-4 1.4-1.4L11 13.2l4.6-4.6L17 10l-6 6Z" /></svg>
      </Box>
      <Typography sx={{ fontWeight: 700, fontSize: 18, letterSpacing: -0.4 }}>AegisOps</Typography>
    </Stack>
  );
}

function PageJump() {
  const router = useRouter();
  return (
    <Autocomplete size="small" options={NAV} getOptionLabel={(o) => o.label} blurOnSelect clearOnBlur
      onChange={(_, v) => v && router.push(v.href)} sx={{ width: { xs: 160, md: 280 } }}
      renderInput={(p) => (
        <TextField {...p} placeholder="Jump to a page…" aria-label="Jump to a page"
          slotProps={{ input: { ...p.InputProps, startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment> } }} />
      )} />
  );
}

export default function Shell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const theme = useTheme();
  const wide = useMediaQuery(theme.breakpoints.up("md"));
  const [open, setOpen] = useState(false);
  const { mode, toggle } = useColorMode();
  const summary = useApi<Summary>("/dashboard/summary");
  const pending = summary.data?.approvals_pending ?? 0;

  const nav = (
    <Stack sx={{ width: WIDTH, height: "100%", p: 1.5 }}>
      {!wide && <Box sx={{ px: 1.5, py: 1.5 }}><Logo /></Box>}
      <Box sx={{ flex: 1, overflowY: "auto" }}>
        {GROUPS.map((g) => (
          <Box key={g.title} sx={{ mb: 1.5 }}>
            <Typography variant="overline" color="text.secondary" sx={{ px: 1.5, display: "block", opacity: 0.7 }}>{g.title}</Typography>
            <List dense disablePadding>
              {g.items.map((n) => {
                const active = n.href === "/" ? path === "/" : path.startsWith(n.href);
                return (
                  <ListItemButton key={n.href} component={Link} href={n.href} selected={active} onClick={() => setOpen(false)}
                    sx={{ borderRadius: 2.5, mb: 0.25, py: 0.9, position: "relative",
                      "&.Mui-selected::before": { content: '""', position: "absolute", left: -12, top: 10, bottom: 10, width: 3, borderRadius: 3, bgcolor: "primary.main" } }}>
                    <ListItemIcon sx={{ minWidth: 34, "& svg": { fontSize: 20 } }}>{n.icon}</ListItemIcon>
                    <ListItemText primary={n.label} slotProps={{ primary: { fontSize: 14, fontWeight: active ? 600 : 500 } }} />
                    {n.href === "/approvals" && pending > 0 && <Chip size="small" label={pending} color="primary" sx={{ height: 20, fontWeight: 700 }} />}
                  </ListItemButton>
                );
              })}
            </List>
          </Box>
        ))}
      </Box>
    </Stack>
  );

  return (
    <Box sx={{ minHeight: "100vh" }}>
      <Box component="header" sx={{ position: "sticky", top: 0, zIndex: theme.zIndex.appBar, px: { xs: 1.5, md: 2 }, pt: 1.5, pb: 1,
        backdropFilter: "blur(14px)", backgroundColor: alpha(theme.palette.background.default, 0.72) }}>
        <Stack direction="row" spacing={1.5} sx={{ alignItems: "center", height: 52, px: 1.5, borderRadius: 999, border: 1, borderColor: "divider", bgcolor: alpha(theme.palette.background.paper, 0.8) }}>
          {!wide && <IconButton onClick={() => setOpen(true)} aria-label="Open navigation"><MenuIcon /></IconButton>}
          <Box sx={{ width: wide ? WIDTH - 24 : "auto", pl: 0.5 }}><Logo /></Box>
          <Chip label="AI operations" size="small" variant="outlined" sx={{ display: { xs: "none", lg: "flex" }, borderColor: "divider" }} />
          <Box sx={{ flex: 1 }} />
          <Box sx={{ display: { xs: "none", sm: "block" } }}><PageJump /></Box>
          <Tooltip title={mode === "dark" ? "Light mode" : "Dark mode"}>
            <IconButton onClick={toggle} aria-label="Toggle colour mode" sx={{ border: 1, borderColor: "divider" }}>{mode === "dark" ? <LightIcon fontSize="small" /> : <DarkIcon fontSize="small" />}</IconButton>
          </Tooltip>
          <Tooltip title={pending ? `${pending} action(s) waiting for approval` : "Nothing waiting for approval"}>
            <IconButton component={Link} href="/approvals" aria-label="Approvals waiting" sx={{ border: 1, borderColor: "divider" }}>
              <Badge color="primary" variant="dot" invisible={!pending}><BellIcon fontSize="small" /></Badge>
            </IconButton>
          </Tooltip>
        </Stack>
      </Box>
      <Box sx={{ display: "flex", px: { xs: 1.5, md: 2 }, pb: 2, gap: 2 }}>
        {wide ? (
          <Box component="nav" sx={{ width: WIDTH, flexShrink: 0, position: "sticky", top: 84, alignSelf: "flex-start", height: "calc(100vh - 100px)",
            borderRadius: "24px", border: 1, borderColor: "divider", bgcolor: "background.paper" }}>
            {nav}
          </Box>
        ) : (
          <Drawer open={open} onClose={() => setOpen(false)} slotProps={{ paper: { sx: { bgcolor: "background.paper" } } }}>{nav}</Drawer>
        )}
        <Box component="main" sx={{ flex: 1, minWidth: 0, pt: 1 }}>{children}</Box>
      </Box>
    </Box>
  );
}
