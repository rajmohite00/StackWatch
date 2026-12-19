import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

/*
 * Skeletons mirror the real layout of each screen, so content lands where the
 * placeholder was and nothing jumps when data arrives.
 */

function Block({ className }: { className?: string }) {
  return <div className={cn("rounded-xl border border-border bg-surface", className)} />;
}

export function PageHeaderSkeleton({ withAction = true }: { withAction?: boolean }) {
  return (
    <div className="flex items-start justify-between gap-4" aria-hidden="true">
      <div className="space-y-2.5">
        <Skeleton className="h-3 w-28" />
        <Skeleton className="h-7 w-56" />
        <Skeleton className="h-3.5 w-72 max-w-[60vw]" />
      </div>
      {withAction && <Skeleton className="h-8 w-32 rounded-lg" />}
    </div>
  );
}

export function StatRowSkeleton({ count = 4 }: { count?: number }) {
  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4" aria-hidden="true">
      {Array.from({ length: count }).map((_, i) => (
        <div key={i} className="rounded-xl border border-border bg-surface p-5">
          <Skeleton className="h-3 w-24" />
          <Skeleton className="mt-4 h-7 w-20" />
          <Skeleton className="mt-3 h-3 w-16" />
        </div>
      ))}
    </div>
  );
}

export function ChartSkeleton({ className }: { className?: string }) {
  return (
    <div
      className={cn("relative h-[260px] overflow-hidden rounded-xl lg:h-[320px]", className)}
      aria-hidden="true"
    >
      <div className="absolute inset-0 flex flex-col justify-between py-4">
        {Array.from({ length: 5 }).map((_, i) => (
          <div key={i} className="h-px w-full bg-border" />
        ))}
      </div>
      <svg
        className="absolute inset-0 h-full w-full text-[var(--skeleton-highlight)]"
        viewBox="0 0 400 120"
        preserveAspectRatio="none"
      >
        <path
          d="M0 88 C 30 84, 50 70, 80 74 S 130 92, 160 80 S 210 48, 240 56 S 300 84, 330 70 S 380 52, 400 58"
          fill="none"
          stroke="currentColor"
          strokeWidth="3"
          vectorEffect="non-scaling-stroke"
        />
      </svg>
      <Skeleton className="absolute inset-0 opacity-40" />
    </div>
  );
}

export function ProjectCardSkeleton() {
  return (
    <div className="rounded-xl border border-border bg-surface p-5" aria-hidden="true">
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-center gap-3">
          <Skeleton className="h-9 w-9 rounded-lg" />
          <div className="space-y-2">
            <Skeleton className="h-3.5 w-32" />
            <Skeleton className="h-3 w-20" />
          </div>
        </div>
        <Skeleton className="h-6 w-24 rounded-full" />
      </div>
      <Skeleton className="mt-5 h-10 w-full rounded-lg" />
      <div className="mt-4 flex justify-between border-t border-border pt-3">
        <Skeleton className="h-3 w-24" />
        <Skeleton className="h-3 w-16" />
      </div>
    </div>
  );
}

export function ListSkeleton({ rows = 3, className }: { rows?: number; className?: string }) {
  return (
    <div className={cn("space-y-2", className)} aria-hidden="true">
      {Array.from({ length: rows }).map((_, i) => (
        <div
          key={i}
          className="flex items-center justify-between gap-3 rounded-lg border border-border px-3 py-3"
        >
          <div className="flex min-w-0 flex-1 items-center gap-3">
            <Skeleton className="h-2 w-2 rounded-full" />
            <div className="min-w-0 flex-1 space-y-2">
              <Skeleton className="h-3.5" style={{ width: `${60 - i * 9}%` }} />
              <Skeleton className="h-3 w-24" />
            </div>
          </div>
          <Skeleton className="h-5 w-16 rounded-md" />
        </div>
      ))}
    </div>
  );
}

export function OverviewSkeleton() {
  return (
    <div className="space-y-6" role="status" aria-label="Loading overview">
      <StatRowSkeleton />
      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <Skeleton className="h-4 w-24" />
          <Skeleton className="h-3 w-12" />
        </div>
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          <ProjectCardSkeleton />
          <ProjectCardSkeleton />
        </div>
      </div>
      <div className="grid gap-3 lg:grid-cols-2">
        <div className="rounded-xl border border-border bg-surface p-5">
          <Skeleton className="mb-4 h-4 w-28" />
          <ListSkeleton rows={3} />
        </div>
        <div className="rounded-xl border border-border bg-surface p-5">
          <Skeleton className="mb-4 h-4 w-44" />
          <ListSkeleton rows={3} />
        </div>
      </div>
    </div>
  );
}

const CELL_WIDTHS = ["w-40", "w-24", "w-20", "w-28", "w-16"];

export function TableSkeleton({ rows = 5, columns = 4 }: { rows?: number; columns?: number }) {
  const cols = Math.max(2, Math.min(columns, CELL_WIDTHS.length));
  return (
    <div
      className="overflow-hidden rounded-xl border border-border bg-surface"
      role="status"
      aria-label="Loading"
    >
      <div className="flex h-9 items-center gap-8 border-b border-border bg-surface-raised/60 px-4">
        {Array.from({ length: cols }).map((_, c) => (
          <Skeleton key={c} className={cn("h-2.5", c === 0 ? "w-20" : "w-14")} />
        ))}
      </div>
      <div className="divide-y divide-border">
        {Array.from({ length: rows }).map((_, r) => (
          <div key={r} className="flex h-[52px] items-center gap-8 px-4">
            {Array.from({ length: cols }).map((_, c) => (
              <Skeleton
                key={c}
                className={cn("h-3", CELL_WIDTHS[(c + r) % CELL_WIDTHS.length], c === 0 && "w-44")}
              />
            ))}
          </div>
        ))}
      </div>
    </div>
  );
}

export function DetailSkeleton({ withHeader = true }: { withHeader?: boolean }) {
  return (
    <div className="space-y-6" role="status" aria-label="Loading">
      {withHeader && <PageHeaderSkeleton />}
      <StatRowSkeleton />
      <div className="rounded-xl border border-border bg-surface p-5">
        <div className="mb-4 flex items-center justify-between">
          <Skeleton className="h-4 w-36" />
          <Skeleton className="h-7 w-40 rounded-lg" />
        </div>
        <ChartSkeleton />
      </div>
      <TableSkeleton rows={4} />
    </div>
  );
}

export function FormSkeleton({ fields = 4 }: { fields?: number }) {
  return (
    <div className="rounded-xl border border-border bg-surface p-5" role="status" aria-label="Loading">
      <Skeleton className="h-4 w-40" />
      <Skeleton className="mt-2 h-3 w-64" />
      <div className="mt-6 space-y-5">
        {Array.from({ length: fields }).map((_, i) => (
          <div key={i} className="space-y-2">
            <Skeleton className="h-3 w-24" />
            <Skeleton className="h-9 w-full rounded-lg" />
          </div>
        ))}
      </div>
      <div className="mt-6 flex justify-end">
        <Skeleton className="h-9 w-28 rounded-lg" />
      </div>
    </div>
  );
}

/** Full workspace frame shown while the session is being checked. */
export function ShellSkeleton() {
  return (
    <div className="flex min-h-screen bg-background" role="status" aria-label="Loading workspace">
      <aside className="hidden w-[248px] shrink-0 border-r border-border bg-sidebar-bg lg:block">
        <div className="flex h-14 items-center gap-2.5 px-4">
          <Skeleton className="h-6 w-6 rounded-md" />
          <Skeleton className="h-3.5 w-24" />
        </div>
        <div className="px-3">
          <Skeleton className="h-9 w-full rounded-lg" />
        </div>
        <div className="mt-6 space-y-1 px-3">
          {Array.from({ length: 6 }).map((_, i) => (
            <div key={i} className="flex h-8 items-center gap-2.5 px-2">
              <Skeleton className="h-4 w-4 rounded" />
              <Skeleton className="h-3" style={{ width: `${88 - i * 8}px` }} />
            </div>
          ))}
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex h-14 items-center justify-between border-b border-border bg-surface px-4 lg:px-8">
          <Skeleton className="h-3.5 w-32" />
          <div className="flex gap-2">
            <Skeleton className="h-8 w-8 rounded-lg" />
            <Skeleton className="h-8 w-8 rounded-lg" />
            <Skeleton className="h-8 w-24 rounded-lg" />
          </div>
        </div>
        <div className="mx-auto w-full max-w-[1440px] space-y-6 p-4 md:p-6 lg:p-8">
          <PageHeaderSkeleton />
          <OverviewSkeleton />
        </div>
      </div>
    </div>
  );
}

// Retained for any callers that relied on a bare block.
export { Block as SkeletonBlock };
