"use client";

import { FormSkeleton } from "@/components/feedback/loading-skeletons";
import { useParams, useRouter } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { ErrorState } from "@/components/feedback/error-state";
import { MonitorForm } from "@/components/forms/monitor-form";
import {
  monitorDetailQueryOptions,
  monitorKeys,
  updateMonitor,
  type MonitorCreateInput,
} from "@/lib/api/queries/monitors";

export default function EditMonitorPage() {
  const params = useParams<{ orgSlug: string; projectId: string; monitorId: string }>();
  const router = useRouter();
  const queryClient = useQueryClient();

  const monitorQuery = useQuery(monitorDetailQueryOptions(params.monitorId));

  if (monitorQuery.isLoading) {
    return <FormSkeleton fields={6} />;
  }
  if (monitorQuery.error) {
    return <ErrorState error={monitorQuery.error} onRetry={() => void monitorQuery.refetch()} />;
  }
  const monitor = monitorQuery.data;
  if (!monitor) return null;

  async function handleUpdate(payload: MonitorCreateInput) {
    await updateMonitor(params.monitorId, payload);
    await queryClient.invalidateQueries({ queryKey: monitorKeys.detail(params.monitorId) });
    await queryClient.invalidateQueries({ queryKey: monitorKeys.list(params.projectId) });
    toast.success("Monitor updated");
    router.push(`/o/${params.orgSlug}/projects/${params.projectId}/monitors/${params.monitorId}`);
  }

  return (
    <div className="max-w-3xl space-y-4">
      <h2 className="text-lg font-semibold text-text">Edit monitor</h2>
      <MonitorForm
        projectId={params.projectId}
        initial={monitor}
        submitLabel="Save changes"
        onSubmit={handleUpdate}
        onCancel={() =>
          router.push(`/o/${params.orgSlug}/projects/${params.projectId}/monitors/${params.monitorId}`)
        }
      />
    </div>
  );
}
