import { Skeleton } from "@/components/ui/skeleton";

export function OverviewSkeleton() {
  return (
    <div className="space-y-6">
      {/* KPI Cards */}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        {Array.from({ length: 4 }).map((_, i) => (
          <Skeleton key={i} className="h-28 w-full rounded-xl animate-pulse" />
        ))}
      </div>
      {/* Projects table */}
      <div className="space-y-3">
        <Skeleton className="h-5 w-32 rounded-lg" />
        <Skeleton className="h-64 w-full rounded-xl animate-pulse" />
      </div>
      {/* Two cards */}
      <div className="grid gap-4 lg:grid-cols-2">
        <Skeleton className="h-64 w-full rounded-xl animate-pulse" />
        <Skeleton className="h-64 w-full rounded-xl animate-pulse" />
      </div>
    </div>
  );
}

export function TableSkeleton({ rows = 5 }: { rows?: number }) {
  return (
    <div className="space-y-2 rounded-lg border border-border bg-surface p-4">
      {Array.from({ length: rows }).map((_, i) => (
        <Skeleton key={i} className="h-10 w-full animate-pulse" />
      ))}
    </div>
  );
}
