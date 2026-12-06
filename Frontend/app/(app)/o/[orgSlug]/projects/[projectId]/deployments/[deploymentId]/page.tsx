"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, ExternalLink, GitCommitHorizontal } from "lucide-react";
import { DeploymentStatusBadge } from "@/components/deployments/deployment-row";
import { ErrorState } from "@/components/feedback/error-state";
import { RelativeTime } from "@/components/feedback/relative-time";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { deploymentDetailQueryOptions } from "@/lib/api/queries/deployments";

export default function DeploymentDetailPage() {
  const params = useParams<{ orgSlug: string; projectId: string; deploymentId: string }>();
  const deploymentQuery = useQuery(deploymentDetailQueryOptions(params.deploymentId));

  if (deploymentQuery.isLoading) {
    return <Skeleton className="h-64 w-full" />;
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
              <p className="capitalize text-text">{dep.verdict ?? "Not evaluated"}</p>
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
        <CardHeader>
          <CardTitle className="text-base">Performance comparison</CardTitle>
          <CardDescription>
            Automated before/after latency and error-rate verdicts run at +15 min and +60 min after release.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <p className="text-sm text-muted">
            Detailed before/after monitor comparison charts arrive in Phase 6.
          </p>
        </CardContent>
      </Card>
    </div>
  );
}
