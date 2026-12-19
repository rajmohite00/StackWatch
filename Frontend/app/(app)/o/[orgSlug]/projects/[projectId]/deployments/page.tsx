"use client";

import { TableSkeleton } from "@/components/feedback/loading-skeletons";
import { useParams } from "next/navigation";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { DeploymentTimeline } from "@/components/deployments/deployment-timeline";
import { ErrorState } from "@/components/feedback/error-state";
import { Button } from "@/components/ui/button";
import {
  projectDeploymentsQueryOptions,
  type DeploymentStatus,
} from "@/lib/api/queries/deployments";

export default function ProjectDeploymentsPage() {
  const params = useParams<{ orgSlug: string; projectId: string }>();
  const [statusFilter, setStatusFilter] = useState<DeploymentStatus | "">("");
  const [cursor, setCursor] = useState<string | null>(null);

  const deploymentsQuery = useQuery(
    projectDeploymentsQueryOptions(params.projectId, {
      status: statusFilter,
      cursor,
      limit: 25,
    })
  );

  const deployments = deploymentsQuery.data?.data ?? [];
  const nextCursor = deploymentsQuery.data?.next_cursor ?? null;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <select
          aria-label="Filter deployments by status"
          value={statusFilter}
          onChange={(e) => {
            setCursor(null);
            setStatusFilter(e.target.value as DeploymentStatus | "");
          }}
          className="h-9 rounded-md border border-border-strong bg-surface px-3 text-sm text-text"
        >
          <option value="">All statuses</option>
          <option value="success">Succeeded</option>
          <option value="failure">Failed</option>
          <option value="error">Error</option>
          <option value="in_progress">In progress</option>
          <option value="pending">Pending</option>
          <option value="inactive">Inactive</option>
        </select>
      </div>

      {deploymentsQuery.isLoading ? (
        <TableSkeleton rows={6} columns={5} />
      ) : deploymentsQuery.error ? (
        <ErrorState
          error={deploymentsQuery.error}
          onRetry={() => void deploymentsQuery.refetch()}
        />
      ) : (
        <>
          <DeploymentTimeline deployments={deployments} orgSlug={params.orgSlug} />
          {nextCursor && (
            <div className="flex justify-end">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setCursor(nextCursor)}
              >
                Load older deployments
              </Button>
            </div>
          )}
        </>
      )}
    </div>
  );
}
