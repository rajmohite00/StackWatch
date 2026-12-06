import { queryOptions } from "@tanstack/react-query";
import { apiFetch } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";

export type AnalysisRead = components["schemas"]["AnalysisRead"];
export type AnalysisCreateRequest = components["schemas"]["AnalysisCreateRequest"];
export type AnalysisFeedbackCreate = components["schemas"]["AnalysisFeedbackCreate"];
export type FeedbackRating = components["schemas"]["FeedbackRating"];
export type EvidenceItem = components["schemas"]["EvidenceItem"];
export type RootCauseAnalysis = components["schemas"]["RootCauseAnalysis"];
export type Hypothesis = components["schemas"]["Hypothesis"];
export type RecommendedAction = components["schemas"]["RecommendedAction"];
export type DeploymentCorrelation = components["schemas"]["DeploymentCorrelation"];
export type Confidence = components["schemas"]["Confidence"];
export type JobStatus = components["schemas"]["JobStatus"];
export type MetaRead = components["schemas"]["MetaRead"];

export type IncidentReportImpact = {
  ai_impact_summary: string;
  total_checks: number;
  failed_checks: number;
  uptime_pct: number | null;
  error_rate: number | null;
};

export type IncidentReportTimelineEntry = {
  timestamp: string;
  kind: string;
  actor_name: string | null;
  summary: string;
};

export type IncidentReportJson = {
  incident_id: string;
  title: string;
  project_name: string;
  monitor_name: string | null;
  severity: string;
  status: string;
  opened_at: string;
  acknowledged_at: string | null;
  resolved_at: string | null;
  duration_seconds: number;
  analysis_id: string;
  ai_summary: string;
  impact: IncidentReportImpact;
  timeline: IncidentReportTimelineEntry[];
  possible_causes: Hypothesis[];
  deployment_correlation: DeploymentCorrelation;
  actions_taken: IncidentReportTimelineEntry[];
  recommended_follow_ups: RecommendedAction[];
  missing_evidence: string[];
  evidence: EvidenceItem[];
  generated_at: string;
  disclaimer: string;
};

export const aiKeys = {
  meta: ["meta"] as const,
  incidentAnalyses: (incidentId: string) => ["incident", incidentId, "analyses"] as const,
  analysisDetail: (analysisId: string) => ["analysis", analysisId] as const,
  incidentReport: (incidentId: string) => ["incident", incidentId, "report", "json"] as const,
};

export const metaQueryOptions = () =>
  queryOptions({
    queryKey: aiKeys.meta,
    queryFn: () => apiFetch<MetaRead>("/meta"),
    staleTime: 5 * 60_000,
  });

export const incidentAnalysesQueryOptions = (incidentId: string) =>
  queryOptions({
    queryKey: aiKeys.incidentAnalyses(incidentId),
    queryFn: () =>
      apiFetch<{ data: AnalysisRead[] }>(`/incidents/${incidentId}/analyses`).then((r) => r.data),
    refetchInterval: (query) => {
      const items = query.state.data;
      const latest = items?.[0];
      if (latest && (latest.status === "queued" || latest.status === "running")) {
        return 3_000;
      }
      return 30_000;
    },
  });

export const incidentReportJsonQueryOptions = (incidentId: string) =>
  queryOptions({
    queryKey: aiKeys.incidentReport(incidentId),
    queryFn: () => apiFetch<IncidentReportJson>(`/incidents/${incidentId}/report?format=json`),
    retry: false,
  });

export async function triggerIncidentAnalysis(
  incidentId: string,
  input: AnalysisCreateRequest = { use_source_code: false }
): Promise<AnalysisRead> {
  const res = await apiFetch<{ data: AnalysisRead }>(`/incidents/${incidentId}/analyses`, {
    method: "POST",
    body: input,
  });
  return res.data;
}

export async function submitAnalysisFeedback(
  analysisId: string,
  input: AnalysisFeedbackCreate
): Promise<void> {
  await apiFetch<void>(`/analyses/${analysisId}/feedback`, {
    method: "POST",
    body: input,
  });
}

export async function downloadIncidentReportFile(
  incidentId: string,
  format: "md" | "json"
): Promise<void> {
  const response = await fetch(`/api/v1/incidents/${incidentId}/report?format=${format}`, {
    credentials: "include",
  });
  if (!response.ok) {
    let msg = `Report download failed (${response.status}).`;
    try {
      const body = (await response.json()) as { error?: { message?: string } };
      if (body?.error?.message) {
        msg = body.error.message;
      }
    } catch {
      // Ignore non-JSON error body.
    }
    throw new Error(msg);
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `incident-${incidentId}-report.${format}`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}
