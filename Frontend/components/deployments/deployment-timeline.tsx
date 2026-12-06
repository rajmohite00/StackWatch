"use client";

import { Rocket } from "lucide-react";
import { EmptyState } from "@/components/feedback/empty-state";
import { DeploymentRow } from "@/components/deployments/deployment-row";
import type { DeploymentRead } from "@/lib/api/queries/deployments";

export function DeploymentTimeline({
  deployments,
  orgSlug,
}: {
  deployments: DeploymentRead[];
  orgSlug: string;
}) {
  if (deployments.length === 0) {
    return (
      <EmptyState
        icon={Rocket}
        title="No deployments recorded"
        description="Connect a GitHub repository or push releases with a deploy token in CI."
      />
    );
  }

  return (
    <div className="space-y-3">
      {deployments.map((dep) => (
        <DeploymentRow key={dep.id} deployment={dep} orgSlug={orgSlug} />
      ))}
    </div>
  );
}
