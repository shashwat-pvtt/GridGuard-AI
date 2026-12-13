import axios, { AxiosError } from "axios";
import type {
  AdminUser,
  AgentExecutionLog,
  AgentHealthResponse,
  AgentInvestigateRequest,
  DbCheckResponse,
  DiscoveryHealthResponse,
  DiscoveryResolveRequest,
  DiscoveryResolveResponse,
  DiscoverySearchResponse,
  Feeder,
  FeederStatus,
  Investigation,
  InvestigationPriority,
  InvestigationStatus,
  ModelPrediction,
  PaginatedResponse,
  PredictionType,
  StructuredInvestigationReport,
  SystemHealthResponse,
  TelemetryRecord,
  TelemetrySourceType,
  TokenResponse,
  Transformer,
  TransformerStatus,
} from "../types/api";

export const TOKEN_STORAGE_KEY = "gridguard_access_token";
export const USER_STORAGE_KEY = "gridguard_admin_user";

export const API_BASE_URL = (
  (import.meta.env.VITE_API_BASE_URL as string | undefined) ||
  "http://localhost:8000"
)
  .trim()
  .replace(/\/+$/, "");

let unauthorizedCallback: (() => void) | null = null;

export function setUnauthorizedHandler(handler: () => void): void {
  unauthorizedCallback = handler;
}

export function getStoredToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setStoredSession(token: string, username: string): void {
  try {
    localStorage.setItem(TOKEN_STORAGE_KEY, token);
    localStorage.setItem(USER_STORAGE_KEY, username);
  } catch {
    // Ignore storage unavailability
  }
}

export function clearStoredSession(): void {
  try {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
    localStorage.removeItem(USER_STORAGE_KEY);
  } catch {
    // Ignore storage unavailability
  }
}

export function getStoredUsername(): string | null {
  try {
    return localStorage.getItem(USER_STORAGE_KEY);
  } catch {
    return null;
  }
}

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 30000,
  headers: {
    "Content-Type": "application/json",
  },
});

apiClient.interceptors.request.use((config) => {
  const token = getStoredToken();
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

apiClient.interceptors.response.use(
  (response) => response,
  (error: AxiosError) => {
    const requestUrl = error.config?.url || "";
    const isAuthLogin = requestUrl.includes("/api/v1/auth/login");
    if (error.response?.status === 401 && !isAuthLogin) {
      clearStoredSession();
      unauthorizedCallback?.();
    }
    return Promise.reject(error);
  }
);

export function extractApiErrorMessage(
  err: unknown,
  fallback = "Request failed."
): string {
  if (axios.isAxiosError(err)) {
    const data = err.response?.data as { detail?: unknown; message?: string } | undefined;
    if (typeof data?.detail === "string" && data.detail.trim()) {
      return data.detail;
    }
    if (Array.isArray(data?.detail) && data.detail.length > 0) {
      const first = data.detail[0] as { msg?: string; loc?: unknown[] };
      if (first?.msg) {
        return first.msg;
      }
    }
    if (typeof data?.message === "string" && data.message.trim()) {
      return data.message;
    }
    if (err.message) {
      return err.message;
    }
  } else if (err instanceof Error && err.message) {
    return err.message;
  }
  return fallback;
}

// System / Health endpoints (public)
export async function getSystemHealth(): Promise<SystemHealthResponse> {
  const { data } = await apiClient.get<SystemHealthResponse>("/health");
  return data;
}

export async function getDbCheck(): Promise<DbCheckResponse> {
  const { data } = await apiClient.get<DbCheckResponse>("/db-check");
  return data;
}

export async function getAgentsHealth(): Promise<AgentHealthResponse> {
  const { data } = await apiClient.get<AgentHealthResponse>("/api/v1/agents/health");
  return data;
}

export async function getDiscoveryHealth(): Promise<DiscoveryHealthResponse> {
  const { data } = await apiClient.get<DiscoveryHealthResponse>("/api/v1/discovery/health");
  return data;
}

// Auth endpoints
export async function loginAdmin(username: string, password: string): Promise<TokenResponse> {
  const { data } = await apiClient.post<TokenResponse>("/api/v1/auth/login", {
    username,
    password,
  });
  return data;
}

export async function logoutAdmin(): Promise<void> {
  try {
    await apiClient.post("/api/v1/auth/logout");
  } finally {
    clearStoredSession();
  }
}

export async function getMe(): Promise<AdminUser> {
  const { data } = await apiClient.get<AdminUser>("/api/v1/auth/me");
  return data;
}

// Feeders
export async function listFeeders(params?: {
  status?: FeederStatus;
  search?: string;
  limit?: number;
  offset?: number;
}): Promise<PaginatedResponse<Feeder>> {
  const { data } = await apiClient.get<PaginatedResponse<Feeder>>("/api/feeders", { params });
  return data;
}

export async function getFeeder(feederId: number): Promise<Feeder> {
  const { data } = await apiClient.get<Feeder>(`/api/feeders/${feederId}`);
  return data;
}

// Transformers, Telemetry, Predictions
export async function listTransformers(params?: {
  feeder_id?: number;
  status?: TransformerStatus;
  search?: string;
  limit?: number;
  offset?: number;
}): Promise<PaginatedResponse<Transformer>> {
  const { data } = await apiClient.get<PaginatedResponse<Transformer>>("/api/transformers", {
    params,
  });
  return data;
}

export async function getTransformer(transformerId: number): Promise<Transformer> {
  const { data } = await apiClient.get<Transformer>(`/api/transformers/${transformerId}`);
  return data;
}

export async function listTransformerTelemetry(
  transformerId: number,
  params?: {
    source_type?: TelemetrySourceType;
    start_time?: string;
    end_time?: string;
    limit?: number;
    offset?: number;
  }
): Promise<PaginatedResponse<TelemetryRecord>> {
  const { data } = await apiClient.get<PaginatedResponse<TelemetryRecord>>(
    `/api/transformers/${transformerId}/telemetry`,
    { params }
  );
  return data;
}

export async function listTransformerPredictions(
  transformerId: number,
  params?: {
    prediction_type?: PredictionType;
    model_name?: string;
    anomaly_detected?: boolean;
    limit?: number;
    offset?: number;
  }
): Promise<PaginatedResponse<ModelPrediction>> {
  const { data } = await apiClient.get<PaginatedResponse<ModelPrediction>>(
    `/api/transformers/${transformerId}/predictions`,
    { params }
  );
  return data;
}

// Investigations & Agent Logs
export async function listInvestigations(params?: {
  transformer_id?: number;
  status?: InvestigationStatus;
  priority?: InvestigationPriority;
  diagnosis_uncertain?: boolean;
  limit?: number;
  offset?: number;
}): Promise<PaginatedResponse<Investigation>> {
  const { data } = await apiClient.get<PaginatedResponse<Investigation>>("/api/investigations", {
    params,
  });
  return data;
}

export async function getInvestigation(investigationId: number): Promise<Investigation> {
  const { data } = await apiClient.get<Investigation>(`/api/investigations/${investigationId}`);
  return data;
}

export async function listInvestigationLogs(
  investigationId: number,
  params?: { limit?: number; offset?: number }
): Promise<PaginatedResponse<AgentExecutionLog>> {
  const { data } = await apiClient.get<PaginatedResponse<AgentExecutionLog>>(
    `/api/investigations/${investigationId}/logs`,
    { params }
  );
  return data;
}

// Multi-Agent Intelligence v1
export async function runMultiAgentInvestigation(
  payload: AgentInvestigateRequest
): Promise<StructuredInvestigationReport> {
  const { data } = await apiClient.post<StructuredInvestigationReport>(
    "/api/v1/agents/investigate",
    payload,
    { timeout: 60000 }
  );
  return data;
}

export async function getAgentInvestigation(
  investigationId: number
): Promise<StructuredInvestigationReport> {
  const { data } = await apiClient.get<StructuredInvestigationReport>(
    `/api/v1/agents/investigations/${investigationId}`
  );
  return data;
}

// Tool Discovery (Wellknown)
export async function searchDiscovery(params?: {
  q?: string;
  capability?: string;
  protocol?: "mcp" | "a2a" | "openapi" | "http";
  status?: "live" | "recently_observed" | "unavailable" | "unknown";
  kind?: "agent" | "mcp_server" | "tool" | "api";
  limit?: number;
  offset?: number;
}): Promise<DiscoverySearchResponse> {
  const { data } = await apiClient.get<DiscoverySearchResponse>("/api/v1/discovery/search", {
    params,
  });
  return data;
}

export async function resolveDiscovery(
  payload: DiscoveryResolveRequest
): Promise<DiscoveryResolveResponse> {
  const { data } = await apiClient.post<DiscoveryResolveResponse>(
    "/api/v1/discovery/resolve",
    payload
  );
  return data;
}
