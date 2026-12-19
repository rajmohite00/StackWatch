import { cn } from "@/lib/utils";

/**
 * StackWatch mark: a flat tile with a single check trace through it —
 * a steady line that spikes once, the way a monitor sees an incident.
 */
export function BrandMark({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      aria-hidden="true"
      className={cn("h-6 w-6 shrink-0", className)}
    >
      <rect width="24" height="24" rx="6" className="fill-primary" />
      <path
        d="M4.5 13h4l1.6-4.5 3 8 1.9-5.5H19.5"
        fill="none"
        strokeWidth="1.75"
        strokeLinecap="round"
        strokeLinejoin="round"
        className="stroke-primary-foreground"
      />
    </svg>
  );
}

export function BrandWordmark({
  className,
  markClassName,
}: {
  className?: string;
  markClassName?: string;
}) {
  return (
    <span className={cn("inline-flex items-center gap-2", className)}>
      <BrandMark className={markClassName} />
      <span className="text-[15px] font-semibold tracking-[-0.01em] text-text">StackWatch</span>
    </span>
  );
}
