import React, { useEffect, useState } from "react";
import { AtmoGraphAPI } from "./api/client";
import { Layout, NavTab } from "./components/Layout";
import { AlertItem, AuthUser, SystemHealth } from "./types/atmograph";
import { ExecutiveDashboard } from "./pages/ExecutiveDashboard";
import { GlobalMapPage } from "./pages/GlobalMapPage";
import { GraphExplorerPage } from "./pages/GraphExplorerPage";
import { SupplierIntelligencePage } from "./pages/SupplierIntelligencePage";
import { InputIntelligencePage } from "./pages/InputIntelligencePage";
import { DisruptionIntelligencePage } from "./pages/DisruptionIntelligencePage";
import { RiskAndMLPage } from "./pages/RiskAndMLPage";
import { AnalyticsWorkspacePage } from "./pages/AnalyticsWorkspacePage";
import { ScenarioSimulatorPage } from "./pages/ScenarioSimulatorPage";
import { ReportsAndAdminPage } from "./pages/ReportsAndAdminPage";

export function App() {
  const [activeTab, setActiveTab] = useState<NavTab>("dashboard");
  const [globalSearchQuery, setGlobalSearchQuery] = useState("");
  const [graphCenterId, setGraphCenterId] = useState<string | null>(null);
  const [health, setHealth] = useState<SystemHealth | null>(null);
  const [alerts, setAlerts] = useState<AlertItem[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [user, setUser] = useState<AuthUser | null>(null);

  const refreshAlerts = async () => {
    try {
      const res = await AtmoGraphAPI.getAlerts();
      setAlerts(res.items || []);
      setUnreadCount(res.unread_count || 0);
    } catch {
      // Non-fatal if backend offline during standalone render
    }
  };

  useEffect(() => {
    AtmoGraphAPI.getHealth().then(setHealth).catch(() => setHealth(null));
    refreshAlerts();

    if (localStorage.getItem("atmograph_token")) {
      AtmoGraphAPI.getMe().then(setUser).catch(() => localStorage.removeItem("atmograph_token"));
    }

    // Live WebSocket alert stream when running in browser
    let ws: WebSocket | null = null;
    try {
      const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
      ws = new WebSocket(`${proto}//${window.location.host}/api/v1/ws/alerts`);
      ws.onmessage = (evt) => {
        try {
          const msg = JSON.parse(evt.data);
          if (msg.type === "ALERT_SNAPSHOT") {
            setAlerts(msg.items || []);
            setUnreadCount(msg.unread_count || 0);
          } else if (msg.type === "ALERT_CREATED" && msg.alert) {
            setAlerts((prev) => [msg.alert, ...prev]);
            setUnreadCount((c) => c + 1);
          }
        } catch {
          // ignore malformed frame
        }
      };
    } catch {
      // ignore ws errors in headless test environments
    }

    return () => {
      if (ws && ws.readyState === WebSocket.OPEN) ws.close();
    };
  }, []);

  const handleGlobalSearch = (q: string) => {
    setGlobalSearchQuery(q);
    const upper = q.toUpperCase();
    if (/^P\d+$/.test(upper) || /^N\d+$/.test(upper)) {
      setGraphCenterId(upper);
      setActiveTab("graph");
    } else if (upper.includes("WAFER") || upper.includes("EUV") || upper.includes("TOOL")) {
      setActiveTab("inputs");
    } else {
      setActiveTab("suppliers");
    }
  };

  const handleInspectEntity = (id: string) => {
    setGraphCenterId(id);
    setActiveTab("graph");
  };

  const handleMarkRead = async (id: string) => {
    await AtmoGraphAPI.markAlertRead(id);
    refreshAlerts();
  };

  const handleMarkAllRead = async () => {
    await AtmoGraphAPI.markAllAlertsRead();
    refreshAlerts();
  };

  return (
    <Layout
      activeTab={activeTab}
      onSelectTab={setActiveTab}
      onGlobalSearch={handleGlobalSearch}
      health={health}
      alerts={alerts}
      unreadCount={unreadCount}
      onMarkAlertRead={handleMarkRead}
      onMarkAllRead={handleMarkAllRead}
      user={user}
      onUserChange={setUser}
    >
      {activeTab === "dashboard" && (
        <ExecutiveDashboard onNavigate={setActiveTab} onInspectEntity={handleInspectEntity} />
      )}
      {activeTab === "map" && <GlobalMapPage />}
      {activeTab === "graph" && <GraphExplorerPage initialCenterId={graphCenterId} />}
      {activeTab === "suppliers" && <SupplierIntelligencePage initialQuery={globalSearchQuery} />}
      {activeTab === "inputs" && <InputIntelligencePage initialQuery={globalSearchQuery} />}
      {activeTab === "disruptions" && <DisruptionIntelligencePage onAlertRefresh={refreshAlerts} />}
      {activeTab === "risk_ml" && <RiskAndMLPage />}
      {activeTab === "analytics" && <AnalyticsWorkspacePage />}
      {activeTab === "simulator" && <ScenarioSimulatorPage onAlertRefresh={refreshAlerts} />}
      {activeTab === "reports" && <ReportsAndAdminPage user={user} />}
    </Layout>
  );
}

export default App;
