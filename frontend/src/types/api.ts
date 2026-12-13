export type FeederStatus = "ACTIVE" | "INACTIVE" | "MAINTENANCE";
export type TransformerStatus = "ACTIVE" | "INACTIVE" | "MAINTENANCE";
export type TelemetrySourceType = "REAL" | "SIMULATED";
export type PredictionType =
  | "LOAD_FORECAST"
  | "ANOMALY_DETECTION"
  | "TRANSFORMER_HEALTH";
export type TriggerType = "AUTOMATIC" | "MANUAL";
export type InvestigationPriority = "LOW" | "NORMAL" | "MEDIUM" | "HIGH" | "CRITICAL";
export type InvestigationStatus =
  | "PENDING"
  | "IN_PROGRESS"
  | "COMPLETED"
  | "FAILED"
  | "REQUIRES_REVIEW";
export type ExecutionStatus = "STARTED" | "SUCCESS" | "FAILED" | "SKIPPED";

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface TokenResponse {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  expires_at: string;
  username: string;
}

export interface AdminUser {
  username: string;
  role: "admin";
  authenticated: boolean;
}

export interface SystemHealthResponse {
  status: string;
  application: string;
}

export interface DbCheckResponse {
  status: string;
  database?: string;
  postgresql_version?: string;
  message?: string;
}

export interface AgentHealthResponse {
  status: string;
  gemini_configured: boolean;
  gemini_model: string;
  langgraph_ready: boolean;
  ml_artifacts_ready: Record<string, boolean>;
  database_connected: boolean;
}

export interface DiscoveryHealthResponse {
  status: string;
  wellknown_base_url: string;
  api_key_configured: boolean;
  wellknown_reachable: boolean;
  checked_at_utc: string;
  index_stats: Record<string, unknown>;
  error: string | null;
}

export interface Feeder {
  feeder_id: number;
  feeder_code: string;
  name: string;
  nominal_voltage_kv: string | number;
  status: FeederStatus;
  created_at: string;
}

export interface Transformer {
  transformer_id: number;
  feeder_id: number;
  asset_code: string;
  name: string;
  rated_capacity_kva: string | number;
  primary_voltage_kv: string | number | null;
  secondary_voltage_kv: string | number | null;
  installation_date: string | null;
  status: TransformerStatus;
  created_at: string;
}

export interface TelemetryRecord {
  telemetry_id: number;
  transformer_id: number;
  recorded_at: string;
  load_kva: string | number | null;
  voltage_pu: string | number | null;
  current_a: string | number | null;
  temperature_c: string | number | null;
  frequency_hz: string | number | null;
  source_type: TelemetrySourceType;
  source_name: string | null;
  created_at: string;
}

export interface ModelPrediction {
  prediction_id: number;
  transformer_id: number;
  model_name: string;
  model_version: string | null;
  prediction_type: PredictionType;
  predicted_load_kva: string | number | null;
  anomaly_detected: boolean | null;
  anomaly_score: string | number | null;
  prediction_horizon_minutes: number | null;
  prediction_result: Record<string, unknown>;
  created_at: string;
}

export interface Investigation {
  investigation_id: number;
  transformer_id: number;
  trigger_type: TriggerType;
  priority: InvestigationPriority;
  status: InvestigationStatus;
  summary: string | null;
  findings: Record<string, unknown>;
  recommendations: unknown[];
  diagnosis_uncertain: boolean;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
}

export interface AgentExecutionLog {
  log_id: number;
  investigation_id: number;
  agent_name: string;
  tool_name: string | null;
  execution_status: ExecutionStatus;
  input_data: Record<string, unknown>;
  output_data: Record<string, unknown>;
  error_message: string | null;
  execution_time_ms: number | null;
  executed_at: string;
}

export interface AgentExecutionTrace {
  agent_name: string;
  tool_name: string | null;
  execution_status: ExecutionStatus;
  started_at: string;
  completed_at: string;
  execution_time_ms: number;
  input_summary: Record<string, unknown>;
  output_summary: Record<string, unknown>;
  error_details: string | null;
  model_used: string | null;
}

export interface ForecastingAgentFindings {
  status: string;
  predicted_load_kva: number | null;
  rated_capacity_kva: number | null;
  loading_percentage: number | null;
  overload_predicted: boolean | null;
  model_name: string | null;
  model_version: string | null;
  training_environment: string | null;
  evaluation_context: Record<string, unknown>;
  model_limitations: string;
  error: string | null;
}

export interface AnomalyAgentFindings {
  status: string;
  anomaly_detected: boolean | null;
  anomaly_score: number | null;
  ml_model_finding: string | null;
  deterministic_rule_conditions: string[];
  latest_telemetry_snapshot: Record<string, unknown>;
  explanation: string;
  model_name: string | null;
  model_version: string | null;
  training_environment: string | null;
  error: string | null;
}

export interface TransformerHealthAgentFindings {
  status: string;
  diagnosis_uncertain: boolean;
  dga_data_available: boolean;
  missing_gases: string[];
  reason: string;
  error: string | null;
}

export interface StructuredInvestigationReport {
  investigation_id: number;
  transformer_id: number;
  asset_code: string;
  investigation_timestamp: string;
  operator_query: string;
  selected_agents: string[];
  status: InvestigationStatus;
  forecasting_findings: ForecastingAgentFindings | null;
  anomaly_findings: AnomalyAgentFindings | null;
  transformer_health_findings: TransformerHealthAgentFindings | null;
  risk_priority: InvestigationPriority;
  evidence_summary: string;
  recommended_inspection_actions: string[];
  missing_data: string[];
  diagnosis_uncertain: boolean;
  confidence_uncertainty_explanation: string;
  llm_synthesis_used: boolean;
  llm_model: string | null;
  agent_execution_logs: AgentExecutionTrace[];
}

export interface AgentInvestigateRequest {
  transformer_id?: number;
  asset_code?: string;
  query: string;
  trigger_type?: TriggerType;
  history_limit?: number;
  dga_measurements?: Record<string, number | null>;
}

export interface NormalizedDiscoveredService {
  service_id: string;
  handle: string;
  name: string;
  description: string | null;
  kind: string;
  protocol: string | null;
  protocols: string[];
  capabilities: string[];
  unverified_capabilities: string[];
  endpoint: string | null;
  declared: {
    name: string;
    description: string | null;
    publisher_name: string | null;
    protocols: string[];
    capabilities: string[];
    endpoint: string | null;
  };
  derived: {
    categories: string[];
    unverified_capabilities: string[];
  };
  observed: {
    status: string;
    status_reason: string | null;
    last_observed_ok_at: string | null;
    claim_verified: boolean;
    callable: boolean | null;
  };
  ranking_score: number;
  trust_status: "UNTRUSTED_DISCOVERY_ONLY" | "APPROVED_ALLOWLISTED" | "REJECTED";
  approval_decision: {
    allowed: boolean;
    executable_permitted: boolean;
    grid_control_permitted: boolean;
    requires_human_approval: boolean;
    approval_status: "PENDING_HUMAN_APPROVAL" | "APPROVED" | "REJECTED";
    rejection_reasons: string[];
    matched_allowlist_id: string | null;
  };
}

export interface DiscoverySearchResponse {
  query: string | null;
  total: number;
  count: number;
  offset: number;
  results: NormalizedDiscoveredService[];
  took_ms: number | null;
}

export interface DiscoveryResolveRequest {
  need: string;
  protocols?: string[];
  capabilities?: string[];
  require_live?: boolean;
  remote_only?: boolean;
  claimed_only?: boolean;
  limit?: number;
}

export interface DiscoveryResolveResponse {
  need: string;
  recommendation: {
    agent: string;
    id: string;
    endpoint: string | null;
    confidence: string;
    basis: string;
    trust_warning: string;
  } | null;
  candidates: NormalizedDiscoveredService[];
  relaxed_constraints: string[];
}
