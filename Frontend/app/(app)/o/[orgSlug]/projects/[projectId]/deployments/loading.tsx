import { TableSkeleton } from "@/components/feedback/loading-skeletons";

export default function Loading() {
  return <TableSkeleton rows={6} columns={5} />;
}
