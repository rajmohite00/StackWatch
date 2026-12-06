"use client";

import { useParams, useRouter } from "next/navigation";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { MonitorForm } from "@/components/forms/monitor-form";
import { createMonitor, monitorKeys, type MonitorCreateInput } from "@/lib/api/queries/monitors";
import { projectKeys } from "@/lib/api/queries/projects";

export default function NewMonitorPage() {
  const params = useParams<{ orgSlug: string; projectId: string }>();
  const router = useRouter();
  const queryClient = useQueryClient();

  async function handleCreate(payload: MonitorCreateInput) {
    const created = await createMonitor(params.projectId, payload);
    await queryClient.invalidateQueries({ queryKey: monitorKeys.list(params.projectId) });
    await queryClient.invalidateQueries({ queryKey: projectKeys.detail(params.projectId) });
    toast.success(`Monitor "${created.name}" created.`);
    router.push(`/o/${params.orgSlug}/projects/${params.projectId}/monitors/${created.id}`);
  }

  return (
    <div className="max-w-3xl space-y-4">
      <h2 className="text-lg font-semibold text-text">Create monitor</h2>
      <MonitorForm
        projectId={params.projectId}
        submitLabel="Create monitor"
        onSubmit={handleCreate}
        onCancel={() => router.push(`/o/${params.orgSlug}/projects/${params.projectId}/monitors`)}
      />
    </div>
  );
}
