import { ListSkeleton, PageHeaderSkeleton } from "@/components/feedback/loading-skeletons";

export default function IntegrationsLoading() {
  return (
    <div className="space-y-6">
      <PageHeaderSkeleton />
      <ListSkeleton rows={3} />
    </div>
  );
}
