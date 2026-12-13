export interface SystemHealth {
  status: string;
  api_version: string;
  storage_mode: "neo4j" | "networkx_fallback";
  neo4j_connected: boolean;
  loaded_at: string;
  graph_integrity_passed: boolean;
  total_nodes: number;
  total_relationships: number;
}

export interface RiskItem {
  assessment_id: string;
  entity_id: string;
  entity_name: string;
  entity_label: string;
  risk_score: number;
  risk_level: "LOW" | "MODERATE" | "HIGH" | "CRITICAL";
  data_confidence: number;
  uncertainty: number;
  formula?: string;
  dimension_scores: Record<string, number>;
  weighted_contributions_points: Record<string, number>;
  affected_companies: string[];
  downstream_affected_count: number;
  dependency_paths: string[];
  supporting_evidence: Record<string, unknown>;
  unavailable_dimensions: string[];
  recommended_mitigation: string[];
}

export interface SpofItem {
  input_id: string;
  input_name: string;
  stage_name?: string | null;
  sole_supplier_id: string;
  sole_supplier_name: string;
  sole_supplier_country?: string | null;
  recorded_share?: number | null;
  recommendation?: string;
}

export interface GeoExposureItem {
  country: string;
  organization_supplier_count: number;
  unique_inputs_exposed: number;
  supply_records: number;
}

export interface DisruptionEvent {
  event_id: string;
  event_type: string;
  event_types: string[];
  title: string;
  description?: string | null;
  affected_company_ids: string[];
  affected_input_ids: string[];
  affected_locations: string[];
  affected_ports?: string[];
  country?: string | null;
  countries?: string[];
  start_date?: string | null;
  end_date?: string | null;
  severity: { score: number; level: string };
  source: string;
  source_url?: string | null;
  published_at?: string | null;
  extraction_confidence: number;
  verification_status: "UNVERIFIED" | "VERIFIED" | "NEEDS_REVIEW" | "REJECTED";
  resolved_providers?: Array<Record<string, unknown>>;
  resolved_inputs?: Array<Record<string, unknown>>;
  extracted_facts?: Record<string, unknown>;
}

export interface DashboardOverview {
  data_freshness: string;
  storage_mode: "neo4j" | "networkx_fallback";
  kpis: {
    total_providers: number;
    total_organizations: number;
    total_countries: number;
    total_inputs: number;
    total_stages: number;
    total_graph_nodes: number;
    total_graph_relationships: number;
    single_source_spofs: number;
    active_disruptions: number;
    critical_or_high_disruptions: number;
  };
  single_source_spofs: SpofItem[];
  highest_risk_providers: RiskItem[];
  highest_risk_inputs: RiskItem[];
  geographic_exposure: GeoExposureItem[];
  recent_disruptions: DisruptionEvent[];
}

export interface AlertItem {
  alert_id: string;
  category: string;
  severity: string;
  title: string;
  message: string;
  entity_id?: string | null;
  created_at: string;
  is_read: boolean;
}

export interface AuthUser {
  username: string;
  role: "ADMIN" | "ANALYST";
}
