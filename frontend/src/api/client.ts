import axios from "axios";

const API_BASE = import.meta.env.VITE_API_BASE_URL || "";

export const apiClient = axios.create({
  baseURL: API_BASE,
  timeout: 30000,
});

apiClient.interceptors.request.use((config) => {
  const token = localStorage.getItem("atmograph_token");
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

export function extractErrorMessage(err: unknown): string {
  if (axios.isAxiosError(err)) {
    const detail = err.response?.data?.detail;
    if (typeof detail === "string") return detail;
    return err.message || "Request failed";
  }
  return err instanceof Error ? err.message : "Unexpected error occurred";
}

export const AtmoGraphAPI = {
  getHealth: () => apiClient.get("/api/v1/health").then((r) => r.data),
  getOverview: () => apiClient.get("/api/v1/dashboard/overview").then((r) => r.data),
  getProviders: (params?: Record<string, unknown>) =>
    apiClient.get("/api/v1/entities/providers", { params }).then((r) => r.data),
  getInputs: (params?: Record<string, unknown>) =>
    apiClient.get("/api/v1/entities/inputs", { params }).then((r) => r.data),
  getStages: () => apiClient.get("/api/v1/entities/stages").then((r) => r.data),

  exploreGraph: (params?: { center_id?: string; depth?: number; limit_nodes?: number }) =>
    apiClient.get("/api/v1/graph/explore", { params }).then((r) => r.data),
  getGraphAnalytics: (top_n = 12) =>
    apiClient.get("/api/v1/graph/analytics", { params: { top_n } }).then((r) => r.data),
  traceEntity: (entityId: string, direction = "both", depth = 4) =>
    apiClient.get(`/api/v1/graph/trace/${encodeURIComponent(entityId)}`, { params: { direction, depth } }).then((r) => r.data),
  findPaths: (source_id: string, target_id: string) =>
    apiClient.get("/api/v1/graph/paths", { params: { source_id, target_id } }).then((r) => r.data),

  analyzeNlp: (payload: {
    title: string;
    description: string;
    source: string;
    source_url?: string;
    persist_to_graph: boolean;
  }) => apiClient.post("/api/v1/nlp/analyze", payload).then((r) => r.data),
  ingestRss: (payload: { feed_url: string; limit: number; persist_to_graph: boolean }) =>
    apiClient.post("/api/v1/nlp/ingest-rss", payload).then((r) => r.data),
  getDisruptions: (params?: Record<string, unknown>) =>
    apiClient.get("/api/v1/disruptions", { params }).then((r) => r.data),
  verifyDisruption: (eventId: string, payload: { verification_status: string; reviewer_note?: string }) =>
    apiClient.patch(`/api/v1/disruptions/${encodeURIComponent(eventId)}/verify`, payload).then((r) => r.data),

  assessRisk: (entityId: string, persist = false) =>
    apiClient.get(`/api/v1/risk/assess/${encodeURIComponent(entityId)}`, { params: { persist } }).then((r) => r.data),
  getTopRisks: (entity_label = "Provider", limit = 15) =>
    apiClient.get("/api/v1/risk/top", { params: { entity_label, limit } }).then((r) => r.data),
  getRiskWeights: () => apiClient.get("/api/v1/risk/weights").then((r) => r.data),
  updateRiskWeights: (weights: Record<string, number>) =>
    apiClient.put("/api/v1/risk/weights", weights).then((r) => r.data),

  propagateRipple: (payload: Record<string, unknown>) =>
    apiClient.post("/api/v1/ripple/propagate", payload).then((r) => r.data),

  getMitigationInput: (inputId: string, params?: Record<string, unknown>) =>
    apiClient.get(`/api/v1/mitigation/input/${encodeURIComponent(inputId)}`, { params }).then((r) => r.data),
  getMitigationProvider: (providerId: string) =>
    apiClient.get(`/api/v1/mitigation/provider/${encodeURIComponent(providerId)}`).then((r) => r.data),
  getSingleSourcePortfolio: () =>
    apiClient.get("/api/v1/mitigation/single-source").then((r) => r.data),

  getTwinSnapshots: () => apiClient.get("/api/v1/digital-twin/snapshots").then((r) => r.data),
  getTwinScenarios: () => apiClient.get("/api/v1/digital-twin/scenarios").then((r) => r.data),
  runTwinScenario: (payload: Record<string, unknown>) =>
    apiClient.post("/api/v1/digital-twin/scenarios", payload).then((r) => r.data),
  compareScenarios: (scenario_ids: string[]) =>
    apiClient.post("/api/v1/digital-twin/compare", { scenario_ids }).then((r) => r.data),

  getMLMetrics: () => apiClient.get("/api/v1/predictions/metrics").then((r) => r.data),
  trainMLModels: (epochs = 20) =>
    apiClient.post("/api/v1/predictions/train", null, { params: { epochs } }).then((r) => r.data),
  predictML: (payload: Record<string, unknown>) =>
    apiClient.post("/api/v1/predictions/predict", payload).then((r) => r.data),

  getDataQuality: () => apiClient.get("/api/v1/data/quality").then((r) => r.data),
  getNeo4jStatus: () => apiClient.get("/api/v1/neo4j/status").then((r) => r.data),
  syncNeo4j: (dry_run = true) => apiClient.post("/api/v1/neo4j/sync", { dry_run }).then((r) => r.data),

  getAlerts: (unread_only = false) =>
    apiClient.get("/api/v1/alerts", { params: { unread_only } }).then((r) => r.data),
  markAlertRead: (id: string) =>
    apiClient.patch(`/api/v1/alerts/${encodeURIComponent(id)}/read`).then((r) => r.data),
  markAllAlertsRead: () => apiClient.post("/api/v1/alerts/mark-all-read").then((r) => r.data),

  login: (username: string, password: string) =>
    apiClient.post("/api/v1/auth/login", { username, password }).then((r) => r.data),
  getMe: () => apiClient.get("/api/v1/auth/me").then((r) => r.data),
  getAuditLogs: (limit = 40) =>
    apiClient.get("/api/v1/audit/logs", { params: { limit } }).then((r) => r.data),
  getUsers: () => apiClient.get("/api/v1/auth/users").then((r) => r.data),

  downloadReportUrl: (report_type: string, format: string) =>
    `${API_BASE}/api/v1/reports/export?report_type=${encodeURIComponent(report_type)}&format=${encodeURIComponent(format)}`,
};
