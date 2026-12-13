import { render, screen, waitFor, fireEvent } from "@testing-library/react";
import { describe, expect, it, vi, beforeEach } from "vitest";
import App from "../App";
import { AtmoGraphAPI } from "../api/client";

vi.mock("../api/client", () => ({
  extractErrorMessage: (e: unknown) => (e instanceof Error ? e.message : "error"),
  AtmoGraphAPI: {
    getHealth: vi.fn(),
    getOverview: vi.fn(),
    getAlerts: vi.fn(),
    getProviders: vi.fn(),
    getInputs: vi.fn(),
    getDisruptions: vi.fn(),
    getGraphAnalytics: vi.fn(),
    getTwinScenarios: vi.fn(),
    getDataQuality: vi.fn(),
    getNeo4jStatus: vi.fn(),
    getMe: vi.fn(),
    assessRisk: vi.fn(),
    getMLMetrics: vi.fn(),
    predictML: vi.fn(),
    downloadReportUrl: (rt: string, fmt: string) => `/api/v1/reports/export?report_type=${rt}&format=${fmt}`,
  },
}));

const MOCK_HEALTH = {
  status: "healthy",
  api_version: "v1",
  storage_mode: "networkx_fallback",
  neo4j_connected: false,
  loaded_at: "2026-12-13T16:00:00Z",
  graph_integrity_passed: true,
  total_nodes: 525,
  total_relationships: 1429,
};

const MOCK_OVERVIEW = {
  data_freshness: "2026-12-13T16:00:00Z",
  storage_mode: "networkx_fallback",
  kpis: {
    total_providers: 396,
    total_organizations: 373,
    total_countries: 23,
    total_inputs: 126,
    total_stages: 3,
    total_graph_nodes: 525,
    total_graph_relationships: 1429,
    single_source_spofs: 5,
    active_disruptions: 1,
    critical_or_high_disruptions: 1,
  },
  single_source_spofs: [
    {
      input_id: "N20",
      input_name: "EUV lithography tools",
      sole_supplier_id: "P88",
      sole_supplier_name: "ASML",
      sole_supplier_country: "NLD",
      recorded_share: 100.0,
    },
  ],
  highest_risk_providers: [
    {
      assessment_id: "r1",
      entity_id: "P88",
      entity_name: "ASML",
      entity_label: "Provider",
      risk_score: 62.99,
      risk_level: "HIGH",
      data_confidence: 0.636,
      uncertainty: 0.364,
      dimension_scores: {},
      weighted_contributions_points: {},
      affected_companies: [],
      downstream_affected_count: 18,
      dependency_paths: [],
      supporting_evidence: {},
      unavailable_dimensions: [],
      recommended_mitigation: [],
    },
  ],
  highest_risk_inputs: [],
  geographic_exposure: [{ country: "USA", organization_supplier_count: 90, unique_inputs_exposed: 81, supply_records: 81 }],
  recent_disruptions: [],
};

describe("AtmoGraph Enterprise Frontend", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(AtmoGraphAPI.getHealth).mockResolvedValue(MOCK_HEALTH);
    vi.mocked(AtmoGraphAPI.getOverview).mockResolvedValue(MOCK_OVERVIEW);
    vi.mocked(AtmoGraphAPI.getAlerts).mockResolvedValue({ total: 0, unread_count: 0, items: [] });
    vi.mocked(AtmoGraphAPI.getProviders).mockResolvedValue({ total: 1, items: [{ provider_id: "P88", provider_name: "ASML", provider_type: "organization", country: "NLD", unique_inputs_supplied: 2 }] });
    vi.mocked(AtmoGraphAPI.getTwinScenarios).mockResolvedValue({ total: 0, items: [] });
    vi.mocked(AtmoGraphAPI.getDisruptions).mockResolvedValue({ total: 0, items: [] });
    vi.mocked(AtmoGraphAPI.assessRisk).mockResolvedValue(MOCK_OVERVIEW.highest_risk_providers[0]);
    vi.mocked(AtmoGraphAPI.getMLMetrics).mockResolvedValue({
      is_experimental: true,
      label_origin: "synthetic_ripple_scenarios",
      models: { graphsage: { accuracy: 0.89, f1: 0.72, auroc: 0.99 } },
    });
    vi.mocked(AtmoGraphAPI.predictML).mockResolvedValue({
      is_experimental: true,
      model_used: "graphsage",
      experimental_warning: "Trained on synthetic scenarios",
      top_predictions: [{ entity_id: "P88", entity_name: "ASML", predicted_risk_score: 81.4, baseline_risk_probability: 0.81, predicted_delay_days_est: 14.2 }],
    });
    vi.mocked(AtmoGraphAPI.getDataQuality).mockResolvedValue({
      dataset_version: "1.0.0",
      overall_completeness_pct: 94.5,
      anomalies: { missing_share_records: 10, missing_input_stage_mappings: 0, quarantined_stage_references_count: 1 },
    });
    vi.mocked(AtmoGraphAPI.getNeo4jStatus).mockResolvedValue({
      connection: { database: "atmograph-semiconductor", storage_mode: "networkx_fallback", connected: false },
      integrity: { integrity_passed: true },
    });
  });

  it("renders Executive Control Tower with real API KPIs and honest fallback badge", async () => {
    render(<App />);
    await waitFor(() => {
      expect(screen.getByText("Executive Supply Chain Control Tower")).toBeInTheDocument();
      expect(screen.getByText("396")).toBeInTheDocument();
      expect(screen.getByText("EUV lithography tools")).toBeInTheDocument();
      expect(screen.getByText("NETWORKX FALLBACK")).toBeInTheDocument();
    });
  });

  it("navigates between tabs cleanly (Suppliers & Simulator)", async () => {
    render(<App />);
    await waitFor(() => screen.getByText("Executive Supply Chain Control Tower"));

    fireEvent.click(screen.getByTitle("Supplier Intelligence"));
    await waitFor(() => {
      expect(screen.getByText("Supplier Intelligence Directory")).toBeInTheDocument();
      expect(screen.getByText("ASML")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByTitle("Digital Twin & Ripple"));
    await waitFor(() => {
      expect(screen.getByText("Supply Chain Digital Twin & Ripple Simulator")).toBeInTheDocument();
      expect(screen.getByText(/SIMULATED COUNTERFACTUALS/i)).toBeInTheDocument();
    });
  });

  it("renders Risk & Experimental ML distinction and Reports export links", async () => {
    render(<App />);
    await waitFor(() => screen.getByText("Executive Supply Chain Control Tower"));

    fireEvent.click(screen.getByTitle("Risk & Experimental ML"));
    await waitFor(() => {
      expect(screen.getByText("Explainable Risk Assessment & Experimental GNN Insights")).toBeInTheDocument();
      expect(screen.getByText("DETERMINISTIC GRAPH FORMULA")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByTitle("NLP Disruptions"));
    await waitFor(() => {
      expect(screen.getByText(/Disruption Intelligence/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByTitle("Reports & Governance"));
    await waitFor(() => {
      expect(screen.getByText("Generate Downloadable Intelligence Reports")).toBeInTheDocument();
      expect(screen.getByText(/Export pdf/i)).toBeInTheDocument();
    });
  });

  it("handles API errors cleanly with Retry affordance", async () => {
    vi.mocked(AtmoGraphAPI.getOverview).mockRejectedValueOnce(new Error("API Unavailable"));
    render(<App />);
    await waitFor(() => {
      expect(screen.getByText("Backend Connection / API Error")).toBeInTheDocument();
      expect(screen.getByText("API Unavailable")).toBeInTheDocument();
    });
  });
});
