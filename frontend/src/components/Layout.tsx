import React, { useState } from "react";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Bell,
  Building2,
  ChevronLeft,
  ChevronRight,
  Cpu,
  FileText,
  Globe,
  LogIn,
  LogOut,
  Network,
  Search,
  ShieldAlert,
  Sliders,
  X,
} from "lucide-react";
import { AlertItem, AuthUser, SystemHealth } from "../types/atmograph";
import { AtmoGraphAPI, extractErrorMessage } from "../api/client";

export type NavTab =
  | "dashboard"
  | "map"
  | "graph"
  | "suppliers"
  | "inputs"
  | "disruptions"
  | "risk_ml"
  | "analytics"
  | "simulator"
  | "reports";

interface LayoutProps {
  activeTab: NavTab;
  onSelectTab: (tab: NavTab) => void;
  onGlobalSearch: (query: string) => void;
  health: SystemHealth | null;
  alerts: AlertItem[];
  unreadCount: number;
  onMarkAlertRead: (id: string) => void;
  onMarkAllRead: () => void;
  user: AuthUser | null;
  onUserChange: (u: AuthUser | null) => void;
  children: React.ReactNode;
}

const NAV_ITEMS: Array<{ id: NavTab; label: string; icon: React.ComponentType<{ className?: string }> }> = [
  { id: "dashboard", label: "Executive Control", icon: Activity },
  { id: "map", label: "Global Supply Map", icon: Globe },
  { id: "graph", label: "Graph Explorer", icon: Network },
  { id: "suppliers", label: "Supplier Intelligence", icon: Building2 },
  { id: "inputs", label: "Input Dependencies", icon: Cpu },
  { id: "disruptions", label: "NLP Disruptions", icon: AlertTriangle },
  { id: "risk_ml", label: "Risk & Experimental ML", icon: ShieldAlert },
  { id: "analytics", label: "Analytics Workspace", icon: BarChart3 },
  { id: "simulator", label: "Digital Twin & Ripple", icon: Sliders },
  { id: "reports", label: "Reports & Governance", icon: FileText },
];

export const Layout: React.FC<LayoutProps> = ({
  activeTab,
  onSelectTab,
  onGlobalSearch,
  health,
  alerts,
  unreadCount,
  onMarkAlertRead,
  onMarkAllRead,
  user,
  onUserChange,
  children,
}) => {
  const [collapsed, setCollapsed] = useState(false);
  const [searchInput, setSearchInput] = useState("");
  const [alertsOpen, setAlertsOpen] = useState(false);
  const [loginOpen, setLoginOpen] = useState(false);
  const [username, setUsername] = useState("analyst");
  const [password, setPassword] = useState("");
  const [authError, setAuthError] = useState<string | null>(null);

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (searchInput.trim()) {
      onGlobalSearch(searchInput.trim());
    }
  };

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setAuthError(null);
    try {
      const res = await AtmoGraphAPI.login(username, password);
      localStorage.setItem("atmograph_token", res.access_token);
      onUserChange(res.user);
      setLoginOpen(false);
      setPassword("");
    } catch (err) {
      setAuthError(extractErrorMessage(err));
    }
  };

  const handleLogout = () => {
    localStorage.removeItem("atmograph_token");
    onUserChange(null);
  };

  return (
    <div className="min-h-screen flex bg-obsidian text-slate-100">
      {/* Collapsible Sidebar */}
      <aside
        className={`${
          collapsed ? "w-16" : "w-64"
        } transition-all duration-200 bg-panel border-r border-borderSubtle flex flex-col shrink-0`}
      >
        <div className="h-14 px-3 flex items-center justify-between border-b border-borderSubtle">
          {!collapsed && (
            <div className="flex items-center gap-2 overflow-hidden">
              <div className="h-7 w-7 rounded bg-cyan-500/20 border border-cyan-400/40 flex items-center justify-center text-cyan-400 font-mono font-bold text-xs">
                AG
              </div>
              <div className="truncate">
                <div className="text-sm font-bold tracking-wide text-slate-100">ATMOGRAPH</div>
                <div className="text-[10px] font-mono text-cyan-400/90 uppercase">Supply Intelligence</div>
              </div>
            </div>
          )}
          <button
            onClick={() => setCollapsed(!collapsed)}
            className="p-1.5 rounded hover:bg-panelHover text-slate-400 hover:text-slate-200"
            title="Toggle sidebar"
          >
            {collapsed ? <ChevronRight className="w-4 h-4" /> : <ChevronLeft className="w-4 h-4" />}
          </button>
        </div>

        <nav className="flex-1 py-3 px-2 space-y-1 overflow-y-auto">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active = activeTab === item.id;
            return (
              <button
                key={item.id}
                onClick={() => onSelectTab(item.id)}
                title={item.label}
                className={`w-full flex items-center gap-3 px-2.5 py-2 rounded-md text-xs font-medium transition-colors ${
                  active
                    ? "bg-cyan-500/15 text-cyan-300 border border-cyan-500/30"
                    : "text-slate-400 hover:text-slate-100 hover:bg-panelHover border border-transparent"
                }`}
              >
                <Icon className={`w-4 h-4 shrink-0 ${active ? "text-cyan-400" : ""}`} />
                {!collapsed && <span className="truncate">{item.label}</span>}
              </button>
            );
          })}
        </nav>

        {!collapsed && (
          <div className="p-3 border-t border-borderSubtle text-[11px] font-mono text-slate-400 space-y-1">
            <div className="flex items-center justify-between">
              <span>Nodes</span>
              <span className="text-slate-200">{health?.total_nodes ?? "—"}</span>
            </div>
            <div className="flex items-center justify-between">
              <span>Edges</span>
              <span className="text-slate-200">{health?.total_relationships ?? "—"}</span>
            </div>
          </div>
        )}
      </aside>

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Top Bar */}
        <header className="h-14 bg-panel/90 backdrop-blur border-b border-borderSubtle px-4 flex items-center justify-between gap-4 shrink-0">
          <form onSubmit={handleSearchSubmit} className="relative flex-1 max-w-md">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Search suppliers (ASML, P88) or inputs (Wafer, N20)..."
              className="w-full bg-obsidian border border-borderSubtle rounded-md pl-9 pr-3 py-1.5 text-xs text-slate-100 placeholder-slate-500 focus:outline-none focus:border-cyan-500"
            />
          </form>

          <div className="flex items-center gap-3">
            {/* System Storage Mode Indicator */}
            <div
              className={`hidden md:flex items-center gap-1.5 px-2.5 py-1 rounded border text-[11px] font-mono ${
                health?.neo4j_connected
                  ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-300"
                  : "bg-amber-500/10 border-amber-500/30 text-amber-300"
              }`}
              title="Active graph persistence mode"
            >
              <span
                className={`w-2 h-2 rounded-full ${
                  health?.neo4j_connected ? "bg-emerald-400" : "bg-amber-400"
                }`}
              />
              <span>
                {health ? (health.neo4j_connected ? "NEO4J LIVE" : "NETWORKX FALLBACK") : "OFFLINE"}
              </span>
            </div>

            {/* Notification Bell */}
            <div className="relative">
              <button
                onClick={() => setAlertsOpen(!alertsOpen)}
                className="relative p-2 rounded-md bg-obsidian border border-borderSubtle hover:border-cyan-500/40 text-slate-300"
                aria-label="Notifications"
              >
                <Bell className="w-4 h-4" />
                {unreadCount > 0 && (
                  <span className="absolute -top-1 -right-1 px-1.5 py-0.2 bg-red-500 text-white text-[10px] font-mono rounded-full">
                    {unreadCount}
                  </span>
                )}
              </button>

              {alertsOpen && (
                <div className="absolute right-0 mt-2 w-80 bg-panel border border-borderSubtle rounded-lg shadow-2xl z-50 overflow-hidden">
                  <div className="px-3 py-2 border-b border-borderSubtle flex items-center justify-between">
                    <span className="text-xs font-semibold">Alerts & Telemetry ({unreadCount} unread)</span>
                    <div className="flex items-center gap-2">
                      <button
                        onClick={onMarkAllRead}
                        className="text-[11px] text-cyan-400 hover:underline font-mono"
                      >
                        Mark all read
                      </button>
                      <button onClick={() => setAlertsOpen(false)} className="text-slate-400 hover:text-white">
                        <X className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                  <div className="max-h-72 overflow-y-auto divide-y divide-borderSubtle">
                    {alerts.length === 0 ? (
                      <div className="p-4 text-xs text-slate-400 text-center">
                        No alerts generated yet. Ingest high-severity disruptions or run a scenario.
                      </div>
                    ) : (
                      alerts.slice(0, 12).map((a) => (
                        <div
                          key={a.alert_id}
                          onClick={() => onMarkAlertRead(a.alert_id)}
                          className={`p-3 text-xs cursor-pointer hover:bg-panelHover ${
                            a.is_read ? "opacity-60" : "bg-cyan-500/5"
                          }`}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-semibold text-slate-200 truncate">{a.title}</span>
                            <span className="text-[10px] font-mono text-amber-400">{a.severity}</span>
                          </div>
                          <div className="text-slate-400 mt-1">{a.message}</div>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              )}
            </div>

            {/* User Profile / Auth */}
            {user ? (
              <div className="flex items-center gap-2 bg-obsidian border border-borderSubtle rounded-md px-2.5 py-1">
                <div className="text-xs font-mono">
                  <span className="text-slate-200">{user.username}</span>{" "}
                  <span className="text-cyan-400">({user.role})</span>
                </div>
                <button
                  onClick={handleLogout}
                  title="Sign out"
                  className="text-slate-400 hover:text-red-400"
                >
                  <LogOut className="w-3.5 h-3.5" />
                </button>
              </div>
            ) : (
              <button
                onClick={() => setLoginOpen(true)}
                className="flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-cyan-500/15 hover:bg-cyan-500/25 border border-cyan-500/30 text-cyan-300 text-xs font-medium"
              >
                <LogIn className="w-3.5 h-3.5" />
                <span>Sign In</span>
              </button>
            )}
          </div>
        </header>

        {/* Workspace Canvas */}
        <main className="flex-1 overflow-y-auto p-4 md:p-6">{children}</main>
      </div>

      {/* Login Modal */}
      {loginOpen && (
        <div className="fixed inset-0 bg-black/70 flex items-center justify-center z-50 p-4">
          <form
            onSubmit={handleLogin}
            className="w-full max-w-sm bg-panel border border-borderSubtle rounded-lg p-5 space-y-4 shadow-2xl"
          >
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-semibold text-slate-100">AtmoGraph Access Control</h3>
              <button type="button" onClick={() => setLoginOpen(false)} className="text-slate-400 hover:text-white">
                <X className="w-4 h-4" />
              </button>
            </div>
            <p className="text-xs text-slate-400">
              Sign in with your Analyst or Admin credentials to access protected audit logs and role permissions.
            </p>
            {authError && <div className="text-xs text-red-400 font-mono">{authError}</div>}
            <div className="space-y-1">
              <label className="text-xs text-slate-400">Username</label>
              <input
                type="text"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                className="w-full bg-obsidian border border-borderSubtle rounded px-3 py-1.5 text-sm text-slate-100"
                required
              />
            </div>
            <div className="space-y-1">
              <label className="text-xs text-slate-400">Password</label>
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full bg-obsidian border border-borderSubtle rounded px-3 py-1.5 text-sm text-slate-100"
                required
              />
            </div>
            <button
              type="submit"
              className="w-full py-2 rounded bg-cyan-600 hover:bg-cyan-500 text-white text-xs font-semibold"
            >
              Authenticate JWT Session
            </button>
          </form>
        </div>
      )}
    </div>
  );
};
