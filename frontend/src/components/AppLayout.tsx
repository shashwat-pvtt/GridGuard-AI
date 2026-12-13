import React, { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  Activity,
  Bot,
  Cable,
  Compass,
  Cpu,
  LayoutDashboard,
  LogOut,
  Menu,
  Settings,
  ShieldCheck,
  TrendingUp,
  User,
  X,
} from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { getDbCheck, getSystemHealth } from "../services/api";

interface NavItem {
  to: string;
  label: string;
  icon: React.ReactNode;
}

const NAV_ITEMS: NavItem[] = [
  { to: "/", label: "Overview", icon: <LayoutDashboard className="h-4 w-4" /> },
  { to: "/feeders", label: "Feeders", icon: <Cable className="h-4 w-4" /> },
  { to: "/transformers", label: "Transformers", icon: <Cpu className="h-4 w-4" /> },
  { to: "/predictions", label: "Predictions", icon: <TrendingUp className="h-4 w-4" /> },
  { to: "/investigations", label: "AI Investigations", icon: <Bot className="h-4 w-4" /> },
  { to: "/discovery", label: "Tool Discovery", icon: <Compass className="h-4 w-4" /> },
  { to: "/settings", label: "Settings", icon: <Settings className="h-4 w-4" /> },
];

const ROUTE_TITLES: Record<string, string> = {
  "/": "Grid Operations Overview",
  "/feeders": "Feeder Monitoring",
  "/transformers": "Transformer Telemetry & Assets",
  "/predictions": "Model Predictions & Forecasting",
  "/investigations": "Multi-Agent AI Investigations",
  "/discovery": "External Tool Discovery",
  "/settings": "System Configuration & Readiness",
};

function resolvePageTitle(pathname: string): string {
  if (ROUTE_TITLES[pathname]) {
    return ROUTE_TITLES[pathname];
  }
  if (pathname.startsWith("/transformers/")) {
    return "Transformer Inspection";
  }
  return "GridGuard AI";
}

export function AppLayout() {
  const { user, logout } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [systemHealthy, setSystemHealthy] = useState<boolean | null>(null);
  const [dbConnected, setDbConnected] = useState<boolean | null>(null);
  const [dbName, setDbName] = useState<string>("");

  useEffect(() => {
    let active = true;
    async function pollStatus() {
      try {
        const [sys, db] = await Promise.allSettled([getSystemHealth(), getDbCheck()]);
        if (!active) return;
        setSystemHealthy(sys.status === "fulfilled" && sys.value.status === "healthy");
        if (db.status === "fulfilled" && db.value.status === "connected") {
          setDbConnected(true);
          setDbName(db.value.database || "");
        } else {
          setDbConnected(false);
        }
      } catch {
        if (!active) return;
        setSystemHealthy(false);
        setDbConnected(false);
      }
    }
    void pollStatus();
    const timer = window.setInterval(() => {
      void pollStatus();
    }, 30000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, []);

  const handleLogout = async () => {
    await logout();
    navigate("/login", { replace: true });
  };

  const pageTitle = resolvePageTitle(location.pathname);

  const statusTone =
    systemHealthy === null || dbConnected === null
      ? "bg-[#1c222b] text-[#9aa4b0] border-[#2c3542]"
      : systemHealthy && dbConnected
      ? "bg-emerald-500/10 text-emerald-300 border-emerald-500/30"
      : "bg-amber-500/10 text-amber-300 border-amber-500/30";

  const statusText =
    systemHealthy === null || dbConnected === null
      ? "Checking telemetry..."
      : systemHealthy && dbConnected
      ? `API Online · ${dbName || "DB Connected"}`
      : systemHealthy
      ? "API Online · DB Degraded"
      : "Backend Unreachable";

  const renderNavLinks = (onClick?: () => void) => (
    <nav className="flex-1 space-y-1 px-3 py-4">
      {NAV_ITEMS.map((item) => (
        <NavLink
          key={item.to}
          to={item.to}
          end={item.to === "/"}
          onClick={onClick}
          className={({ isActive }) =>
            `flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium transition-colors ${
              isActive
                ? "border border-cyan-500/30 bg-cyan-500/10 text-cyan-300"
                : "border border-transparent text-[#9aa4b0] hover:bg-[#191e25] hover:text-[#f3f1eb]"
            }`
          }
        >
          {item.icon}
          <span>{item.label}</span>
        </NavLink>
      ))}
    </nav>
  );

  return (
    <div className="flex min-h-screen bg-[#0e1114] text-[#f3f1eb]">
      {/* Desktop sidebar */}
      <aside className="hidden w-64 shrink-0 flex-col border-r border-[#262e38] bg-[#14181d] lg:flex">
        <div className="flex h-16 items-center gap-2.5 border-b border-[#262e38] px-5">
          <div className="flex h-8 w-8 items-center justify-center rounded border border-cyan-500/40 bg-cyan-500/10 text-cyan-300">
            <Activity className="h-4 w-4" />
          </div>
          <div>
            <div className="text-sm font-semibold tracking-tight text-[#f3f1eb]">
              GridGuard AI
            </div>
            <div className="font-mono text-[10px] uppercase tracking-widest text-[#6b7582]">
              Grid Intelligence
            </div>
          </div>
        </div>

        {renderNavLinks()}

        <div className="border-t border-[#262e38] p-4">
          <div className="flex items-start gap-2 rounded-md border border-[#262e38] bg-[#0e1114] p-2.5 text-[11px] text-[#9aa4b0]">
            <ShieldCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-cyan-400" />
            <span>Advisory monitoring only. Automated equipment actuation is disabled.</span>
          </div>
        </div>
      </aside>

      {/* Mobile sidebar drawer */}
      {sidebarOpen ? (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-black/70"
            onClick={() => setSidebarOpen(false)}
          />
          <aside className="relative z-10 flex w-64 flex-col border-r border-[#262e38] bg-[#14181d]">
            <div className="flex h-16 items-center justify-between border-b border-[#262e38] px-5">
              <div className="flex items-center gap-2.5">
                <Activity className="h-4 w-4 text-cyan-300" />
                <span className="text-sm font-semibold">GridGuard AI</span>
              </div>
              <button
                type="button"
                onClick={() => setSidebarOpen(false)}
                className="rounded p-1 text-[#9aa4b0] hover:bg-[#191e25] hover:text-[#f3f1eb]"
                aria-label="Close navigation"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            {renderNavLinks(() => setSidebarOpen(false))}
          </aside>
        </div>
      ) : null}

      {/* Main area */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-16 items-center justify-between gap-4 border-b border-[#262e38] bg-[#14181d]/95 px-4 backdrop-blur-sm sm:px-6">
          <div className="flex min-w-0 items-center gap-3">
            <button
              type="button"
              onClick={() => setSidebarOpen(true)}
              className="rounded border border-[#262e38] p-1.5 text-[#9aa4b0] hover:bg-[#191e25] hover:text-[#f3f1eb] lg:hidden"
              aria-label="Open navigation"
            >
              <Menu className="h-4 w-4" />
            </button>
            <h1 className="truncate text-base font-semibold tracking-tight text-[#f3f1eb] sm:text-lg">
              {pageTitle}
            </h1>
          </div>

          <div className="flex items-center gap-3">
            <div
              className={`hidden items-center gap-2 rounded border px-2.5 py-1 font-mono text-[11px] sm:inline-flex ${statusTone}`}
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  systemHealthy && dbConnected
                    ? "bg-emerald-400"
                    : systemHealthy === false
                    ? "bg-amber-400"
                    : "bg-[#6b7582]"
                }`}
              />
              <span>{statusText}</span>
            </div>

            <div className="flex items-center gap-2 rounded border border-[#262e38] bg-[#0e1114] px-2.5 py-1 text-xs text-[#f3f1eb]">
              <User className="h-3.5 w-3.5 text-cyan-400" />
              <span className="font-mono text-xs">{user?.username || "admin"}</span>
            </div>

            <button
              type="button"
              onClick={() => void handleLogout()}
              className="inline-flex items-center gap-1.5 rounded border border-[#262e38] bg-[#191e25] px-3 py-1.5 text-xs font-medium text-[#9aa4b0] hover:border-[#3a4656] hover:text-[#f3f1eb]"
            >
              <LogOut className="h-3.5 w-3.5" />
              <span className="hidden sm:inline">Logout</span>
            </button>
          </div>
        </header>

        <main className="flex-1 p-4 sm:p-6">
          <div className="mx-auto max-w-[1440px]">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
}
