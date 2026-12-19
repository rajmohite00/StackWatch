"use client";

import { DetailSkeleton, TableSkeleton } from "@/components/feedback/loading-skeletons";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, ExternalLink, GitCommitHorizontal } from "lucide-react";
import { ComparisonChart } from "@/components/charts/comparison-chart";
import { ComparisonTable } from "@/components/deployments/comparison-table";
import { DeploymentStatusBadge } from "@/components/deployments/deployment-row";
import { ErrorState } from "@/components/feedback/error-state";
import { RelativeTime } from "@/components/feedback/relative-time";
import { VerdictBadge, type VerdictValue } from "@/components/status/verdict-badge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  deploymentComparisonsQueryOptions,
  deploymentDetailQueryOptions,
  type ComparisonPhase,
} from "@/lib/api/queries/deployments";

export default function DeploymentDetailPage() {
  const params = useParams<{ orgSlug: string; projectId: string; deploymentId: string }>();
  const [selectedPhase, setSelectedPhase] = useState<ComparisonPhase | "all">("all");
  const deploymentQuery = useQuery(deploymentDetailQueryOptions(params.deploymentId));
  const comparisonsQuery = useQuery(deploymentComparisonsQueryOptions(params.deploymentId));

  if (deploymentQuery.isLoading) {
    return <DetailSkeleton withHeader={false} />;
  }
  if (deploymentQuery.error) {
    return (
      <ErrorState
        error={deploymentQuery.error}
        onRetry={() => void deploymentQuery.refetch()}
      />
    );
  }

  const dep = deploymentQuery.data;
  if (!dep) return null;

  return (
    <div className="space-y-6">
      <div>
        <Link
          href={`/o/${params.orgSlug}/projects/${params.projectId}/deployments`}
          className="inline-flex items-center gap-1.5 text-sm text-muted hover:text-text"
        >
          <ArrowLeft className="h-4 w-4" />
          <span>Back to deployments</span>
        </Link>
      </div>

      <Card>
        <CardHeader className="space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <DeploymentStatusBadge status={dep.status} />
            <Badge variant="default">{dep.environment}</Badge>
            <Badge variant="secondary">{dep.source.replace(/_/g, " ")}</Badge>
            {dep.inferred && <Badge variant="secondary">Inferred from push</Badge>}
          </div>
          <CardTitle className="text-lg">
            {dep.commit_message || `Deployment ${dep.external_id}`}
          </CardTitle>
          <CardDescription className="flex flex-wrap items-center gap-4 text-xs">
            <span>External ID: {dep.external_id}</span>
            {dep.commit_sha && (
              <span className="inline-flex items-center gap-1 font-mono">
                <GitCommitHorizontal className="h-3.5 w-3.5" />
                {dep.commit_sha}
              </span>
            )}
            {dep.ref && <span className="font-mono">ref: {dep.ref}</span>}
            {dep.commit_author && <span>author: {dep.commit_author}</span>}
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-4 text-sm sm:grid-cols-3">
            <div>
              <p className="text-xs text-muted">Started</p>
              <p className="text-text">
                <RelativeTime value={dep.started_at} />
              </p>
            </div>
            <div>
              <p className="text-xs text-muted">Finished</p>
              <p className="text-text">
                {dep.finished_at ? <RelativeTime value={dep.finished_at} /> : "In progress"}
              </p>
            </div>
            <div>
              <p className="text-xs text-muted">Health verdict</p>
              <div className="mt-0.5">
                {dep.verdict ? (
                  <VerdictBadge verdict={dep.verdict as VerdictValue} />
                ) : (
                  <span className="text-muted">Not evaluated</span>
                )}
              </div>
            </div>
          </div>

          {dep.html_url && (
            <div>
              <a
                href={dep.html_url}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1.5 text-sm font-medium text-accent hover:underline"
              >
                <span>Open release / workflow run</span>
                <ExternalLink className="h-3.5 w-3.5" />
              </a>
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <CardTitle className="text-base">Performance comparison</CardTitle>
            <CardDescription>
              Before/after latency and error-rate evaluation at T+15 min (early) and T+60 min (final).
            </CardDescription>
          </div>
          <div className="flex gap-1">
            {(["all", "final", "early"] as const).map((phaseOpt) => (
              <Button
                key={phaseOpt}
                type="button"
                size="sm"
                variant={selectedPhase === phaseOpt ? "default" : "outline"}
                onClick={() => setSelectedPhase(phaseOpt)}
              >
                {phaseOpt === "all"
                  ? "All phases"
                  : phaseOpt === "final"
                    ? "Final (+60m)"
                    : "Early (+15m)"}
              </Button>
            ))}
          </div>
        </CardHeader>
        <CardContent className="space-y-6">
          {comparisonsQuery.isLoading ? (
            <TableSkeleton rows={3} />
          ) : comparisonsQuery.error ? (
            <ErrorState
              error={comparisonsQuery.error}
              onRetry={() => void comparisonsQuery.refetch()}
            />
          ) : (
            (() => {
              const items = (comparisonsQuery.data ?? []).filter(
                (c) => selectedPhase === "all" || c.phase === selectedPhase
              );
              if (items.length === 0) {
                return (
                  <p className="text-sm text-muted">
                    {dep.status === "success"
                      ? "Comparison evaluation is pending. Early checks run at +16 min and final checks run at +61 min."
                      : "Comparisons are only evaluated for succeeded deployments."}
                  </p>
                );
              }
              return items.map((comp) => (
                <div
                  key={comp.id}
                  className="grid gap-6 rounded-lg border border-border bg-background p-4 lg:grid-cols-2"
                >
                  <ComparisonTable comparison={comp} />
                  <ComparisonChart comparison={comp} />
                </div>
              ));
            })()
          )}
        </CardContent>
      </Card>
    </div>
  );
}
