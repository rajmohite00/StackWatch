import { queryOptions } from "@tanstack/react-query";
import { apiFetch } from "@/lib/api/client";

export type FlowStepType =
  | "navigate"
  | "click"
  | "enter_text"
  | "select_option"
  | "wait_for_element"
  | "verify_element_exists"
  | "verify_text"
  | "verify_url"
  | "verify_page_loaded";

export type FlowStatus = "active" | "paused";
export type FlowRunStatus = "queued" | "running" | "passed" | "failed" | "error";
export type FlowStepStatus = "pending" | "running" | "passed" | "failed" | "skipped";
export type FlowTriggerType = "manual" | "scheduled";

export type FlowStepInput = {
  name: string;
  step_type: FlowStepType;
  selector?: string | null;
  value?: string | null;
  expected_value?: string | null;
  timeout_ms?: number;
  config?: Record<string, unknown>;
};

export type FlowStepRead = {
  id: string;
  step_order: number;
  name: string;
  step_type: FlowStepType;
  selector: string | null;
  value: string | null;
  expected_value: string | null;
  timeout_ms: number;
  config: Record<string, unknown>;
};

export type UserFlowSummaryRead = {
  id: string;
  organization_id: string;
  project_id: string;
  name: string;
  description: string | null;
  base_url: string;
  start_path: string;
  secret_keys: string[];
  is_test_environment_confirmed: boolean;
  status: FlowStatus;
  schedule_enabled: boolean;
  interval_seconds: number;
  timeout_ms: number;
  block_heavy_assets: boolean;
  last_status: FlowRunStatus | null;
  last_duration_ms: number | null;
  last_error_summary: string | null;
  last_failed_step_name: string | null;
  last_run_at: string | null;
  next_run_at: string | null;
  consecutive_failures: number;
  step_count: number;
  created_at: string;
  updated_at: string;
};

export type UserFlowDetailRead = UserFlowSummaryRead & {
  steps: FlowStepRead[];
};

export type UserFlowDashboardStats = {
  total_flows: number;
  active_flows: number;
  passing_flows: number;
  failing_flows: number;
  never_run_flows: number;
};

export type UserFlowListResponse = {
  stats: UserFlowDashboardStats;
  items: UserFlowSummaryRead[];
};

export type FlowStepResultRead = {
  id: string;
  step_order: number;
  step_name: string;
  step_type: FlowStepType;
  status: FlowStepStatus;
  duration_ms: number | null;
  error_message: string | null;
  page_url: string | null;
  started_at: string | null;
  finished_at: string | null;
};

export type FlowExecutionRead = {
  id: string;
  organization_id: string;
  project_id: string;
  flow_id: string;
  flow_name: string | null;
  trigger: FlowTriggerType;
  status: FlowRunStatus;
  runner_mode: string;
  total_steps: number;
  completed_steps: number;
  current_step_order: number | null;
  current_step_name: string | null;
  failed_step_order: number | null;
  failed_step_name: string | null;
  error_message: string | null;
  diagnostics: {
    console_errors?: string[];
    page_errors?: string[];
    blocked_requests?: string[];
    [key: string]: unknown;
  };
  ai_analysis: Record<string, unknown> | null;
  duration_ms: number | null;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
  steps: FlowStepResultRead[];
};

export type UserFlowCreateInput = {
  name: string;
  description?: string | null;
  base_url: string;
  start_path: string;
  is_test_environment_confirmed: boolean;
  schedule_enabled: boolean;
  interval_seconds: number;
  timeout_ms: number;
  block_heavy_assets: boolean;
  secrets?: Record<string, string>;
  steps: FlowStepInput[];
};

export type UserFlowUpdateInput = Partial<UserFlowCreateInput> & {
  status?: FlowStatus;
  remove_secret_keys?: string[];
};

export const STEP_TYPE_LABELS: Record<FlowStepType, string> = {
  navigate: "Navigate to URL",
  click: "Click element",
  enter_text: "Enter text",
  select_option: "Select option",
  wait_for_element: "Wait for element",
  verify_element_exists: "Verify element exists",
  verify_text: "Verify text",
  verify_url: "Verify URL",
  verify_page_loaded: "Verify page loaded",
};

export const FLOW_INTERVAL_OPTIONS = [
  { value: 300, label: "Every 5 minutes" },
  { value: 900, label: "Every 15 minutes" },
  { value: 1800, label: "Every 30 minutes" },
  { value: 3600, label: "Every 1 hour" },
  { value: 7200, label: "Every 2 hours" },
  { value: 21600, label: "Every 6 hours" },
  { value: 86400, label: "Every 24 hours" },
];

export const flowKeys = {
  list: (projectId: string) => ["project", projectId, "flows"] as const,
  detail: (flowId: string) => ["flow", flowId] as const,
  executions: (flowId: string) => ["flow", flowId, "executions"] as const,
  execution: (executionId: string) => ["flow-execution", executionId] as const,
};

export const flowsListQueryOptions = (projectId: string) =>
  queryOptions({
    queryKey: flowKeys.list(projectId),
    queryFn: () => apiFetch<UserFlowListResponse>(`/projects/${projectId}/flows`),
    refetchInterval: 30_000,
  });

export const flowDetailQueryOptions = (flowId: string) =>
  queryOptions({
    queryKey: flowKeys.detail(flowId),
    queryFn: () => apiFetch<UserFlowDetailRead>(`/flows/${flowId}`),
  });

export const flowExecutionsQueryOptions = (flowId: string) =>
  queryOptions({
    queryKey: flowKeys.executions(flowId),
    queryFn: () => apiFetch<FlowExecutionRead[]>(`/flows/${flowId}/executions`),
  });

/**
 * Live execution query with smart polling:
 * polls every 1.5s while queued/running and stops automatically once finished.
 */
export const flowExecutionQueryOptions = (executionId: string) =>
  queryOptions({
    queryKey: flowKeys.execution(executionId),
    queryFn: () => apiFetch<FlowExecutionRead>(`/flows/executions/${executionId}`),
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      if (!status || status === "queued" || status === "running") {
        return 1_500;
      }
      return false;
    },
  });

export function createUserFlow(projectId: string, payload: UserFlowCreateInput) {
  return apiFetch<UserFlowDetailRead>(`/projects/${projectId}/flows`, {
    method: "POST",
    body: payload,
  });
}

export function updateUserFlow(flowId: string, payload: UserFlowUpdateInput) {
  return apiFetch<UserFlowDetailRead>(`/flows/${flowId}`, {
    method: "PATCH",
    body: payload,
  });
}

export function deleteUserFlow(flowId: string) {
  return apiFetch<void>(`/flows/${flowId}`, { method: "DELETE" });
}

export function runUserFlow(flowId: string) {
  return apiFetch<FlowExecutionRead>(`/flows/${flowId}/run`, { method: "POST" });
}

export type SuggestedFlowStep = {
  name: string;
  step_type: FlowStepType;
  selector: string | null;
  value: string | null;
  expected_value: string | null;
};

export type SuggestedFlowCandidate = {
  name: string;
  category: string;
  start_path: string;
  description: string;
  requires_credentials: boolean;
  requires_approval: boolean;
  warning: string | null;
  steps: SuggestedFlowStep[];
};

export type FlowDiscoveryResponse = {
  base_url: string;
  suggestions: SuggestedFlowCandidate[];
  warnings: string[];
};

export function discoverUserFlows(projectId: string, url: string) {
  return apiFetch<FlowDiscoveryResponse>(`/projects/${projectId}/flows/discover`, {
    method: "POST",
    body: { url },
  });
}
