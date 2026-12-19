import { OverviewSkeleton, PageHeaderSkeleton } from "@/components/feedback/loading-skeletons";

export default function OrgLoading() {
  return (
    <div className="space-y-8">
      <PageHeaderSkeleton />
      <OverviewSkeleton />
    </div>
  );
}
