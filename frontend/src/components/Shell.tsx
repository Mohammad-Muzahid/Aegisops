"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";
import {
  AppBar, Box, Chip, Stack, Drawer, IconButton, List, ListItemButton, ListItemIcon, ListItemText, MenuItem, Select,
  Toolbar, Tooltip, Typography, useMediaQuery, useTheme,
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
import AuditIcon from "@mui/icons-material/HistoryEduOutlined";
import MenuIcon from "@mui/icons-material/Menu";
import DarkIcon from "@mui/icons-material/DarkModeOutlined";
import LightIcon from "@mui/icons-material/LightModeOutlined";
import { useColorMode } from "@/app/providers";
import { currentSession, getIdentity, setIdentity, signOut } from "@/services/api";
import { useRouter } from "next/navigation";
import { Button } from "@mui/material";

const NAV = [
  { href: "/", label: "Command Centre", icon: <DashboardIcon /> },
  { href: "/incidents", label: "Incidents", icon: <IncidentIcon /> },
  { href: "/approvals", label: "Approvals", icon: <ApprovalIcon /> },
  { href: "/agents", label: "Agent observability", icon: <AgentIcon /> },
  { href: "/system", label: "System observability", icon: <SystemIcon /> },
  { href: "/software", label: "Software intelligence", icon: <CodeIcon /> },
  { href: "/security", label: "Security", icon: <SecurityIcon /> },
  { href: "/evaluation", label: "Evaluation", icon: <EvalIcon /> },
  { href: "/performance", label: "Performance", icon: <PerfIcon /> },
  { href: "/audit", label: "Audit", icon: <AuditIcon /> },
];
const PEOPLE = [
  { user: "local-dev", roles: "viewer,operator,approver,admin", label: "Local developer (all roles)" },
  { user: "ops.amina", roles: "operator", label: "Amina — operator" },
  { user: "lead.omar", roles: "approver", label: "Omar — approver" },
  { user: "guest", roles: "viewer", label: "Guest — viewer" },
];
const WIDTH = 248;

export default function Shell({ children }: { children: ReactNode }) {
  const path = usePathname();
  const theme = useTheme();
  const wide = useMediaQuery(theme.breakpoints.up("md"));
  const [open, setOpen] = useState(false);
  const { mode, toggle } = useColorMode();
  const [who, setWho] = useState(() => getIdentity().user);
  const router = useRouter();
  const [session, setSession] = useState<ReturnType<typeof currentSession>>(null);
  const [devMode, setDevMode] = useState(true);
  useEffect(() => {
    setSession(currentSession());
    fetch("/api/v1/auth/mode").then((r) => r.json()).then((m) => {
      setDevMode(Boolean(m.dev_identity));
      if (!m.dev_identity && !currentSession() && path !== "/login") router.replace("/login");
    }).catch(() => {});
  }, [path, router]);

  const nav = (
    <Box sx={{ width: WIDTH, pt: 1 }}>
      <List dense>
        {NAV.map((n) => {
          const active = n.href === "/" ? path === "/" : path.startsWith(n.href);
          return (
            <ListItemButton key={n.href} component={Link} href={n.href} selected={active} onClick={() => setOpen(false)}
              sx={{ mx: 1, borderRadius: 2, mb: 0.25 }}>
              <ListItemIcon sx={{ minWidth: 36 }}>{n.icon}</ListItemIcon>
              <ListItemText primary={n.label} />
            </ListItemButton>
          );
        })}
      </List>
    </Box>
  );

  return (
    <Box sx={{ display: "flex", minHeight: "100vh" }}>
      <AppBar position="fixed" color="inherit" sx={{ zIndex: theme.zIndex.drawer + 1, borderBottom: 1, borderColor: "divider" }} elevation={0}>
        <Toolbar sx={{ gap: 1 }}>
          {!wide && (
            <IconButton edge="start" onClick={() => setOpen(true)} aria-label="Open navigation">
              <MenuIcon />
            </IconButton>
          )}
          <Typography variant="h6" sx={{ fontWeight: 700 }}>AegisOps</Typography>
          <Chip label="AI operations" size="small" variant="outlined" sx={{ display: { xs: "none", sm: "flex" } }} />
          <Box sx={{ flex: 1 }} />
          {session ? (
            <Stack direction="row" spacing={1} sx={{ alignItems: "center" }}>
              <Chip size="small" label={`${session.user} · ${session.roles.join(", ")}`} />
              <Button size="small" onClick={() => { signOut(); setSession(null); router.push("/login"); }}>Sign out</Button>
            </Stack>
          ) : devMode ? (<>
          <Button size="small" href="/login" sx={{ display: { xs: "none", sm: "inline-flex" } }}>Sign in</Button>
          <Select size="small" value={who} aria-label="Acting as (development)"
            onChange={(e) => {
              const p = PEOPLE.find((x) => x.user === e.target.value)!;
              setIdentity({ user: p.user, roles: p.roles });
              setWho(p.user);
              window.location.reload();
            }} sx={{ minWidth: { xs: 120, sm: 230 } }}>
            {PEOPLE.map((p) => <MenuItem key={p.user} value={p.user}>{p.label}</MenuItem>)}
          </Select></>) : null}
          <Tooltip title={mode === "dark" ? "Light mode" : "Dark mode"}>
            <IconButton onClick={toggle} aria-label="Toggle colour mode">{mode === "dark" ? <LightIcon /> : <DarkIcon />}</IconButton>
          </Tooltip>
        </Toolbar>
      </AppBar>
      <Drawer variant={wide ? "permanent" : "temporary"} open={wide || open} onClose={() => setOpen(false)}
        sx={{ width: wide ? WIDTH : undefined, "& .MuiDrawer-paper": { width: WIDTH, boxSizing: "border-box", borderRight: 1, borderColor: "divider" } }}>
        <Toolbar />
        {nav}
      </Drawer>
      <Box component="main" sx={{ flex: 1, minWidth: 0, p: { xs: 2, md: 3 } }}>
        <Toolbar />
        {children}
      </Box>
    </Box>
  );
}
