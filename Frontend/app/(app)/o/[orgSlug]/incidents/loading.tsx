import { PageHeaderSkeleton, TableSkeleton } from "@/components/feedback/loading-skeletons";

export default function Loading() {
  return (
    <div className="space-y-6">
      <PageHeaderSkeleton />
      <TableSkeleton rows={6} columns={5} />
    </div>
  );
}
