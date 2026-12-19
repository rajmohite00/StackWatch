import { GitCommitHorizontal, Lightbulb } from "lucide-react";
import { StatusDot } from "@/components/status/status-dot";
import { cn } from "@/lib/utils";

/*
 * A static, code-built preview of a StackWatch monitor: latency trace, the
 * deploy that preceded a spike, the incident it opened and the likely cause.
 * Illustrative data only; it shows what the product does, not live numbers.
 */

// p95 latency in ms, one sample every 10 minutes across ~4 hours.
const P95 = [
  212, 208, 221, 214, 219, 206, 211, 224, 216, 209, 213, 218, 222, 210, 215, 207, 219, 226,
  214, 211, 486, 742, 868, 911, 884, 846, 512, 248, 226, 218, 214, 221,
];
const DEPLOY_AT = 19; // index of the deploy marker
const THRESHOLD = 800;
const W = 520;
const H = 150;
const PAD_X = 4;
const PAD_Y = 10;
const MAX = 1000;

function x(i: number) {
  return PAD_X + (i / (P95.length - 1)) * (W - PAD_X * 2);
}
function y(v: number) {
  return H - PAD_Y - (v / MAX) * (H - PAD_Y * 2);
}

function tracePath(values: number[]) {
  let d = `M ${x(0).toFixed(1)} ${y(values[0]).toFixed(1)}`;
  for (let i = 1; i < values.length; i++) {
    const cx = (x(i - 1) + x(i)) / 2;
    d += ` C ${cx.toFixed(1)} ${y(values[i - 1]).toFixed(1)}, ${cx.toFixed(1)} ${y(values[i]).toFixed(1)}, ${x(i).toFixed(1)} ${y(values[i]).toFixed(1)}`;
  }
  return d;
}

const UPTIME_DAYS = Array.from({ length: 30 }, (_, i) =>
  i === 29 ? "warn" : i === 11 ? "warn" : "up"
);

export function ProductPreview({ className }: { className?: string }) {
  const line = tracePath(P95);
  const area = `${line} L ${x(P95.length - 1).toFixed(1)} ${H} L ${x(0).toFixed(1)} ${H} Z`;
  const deployX = x(DEPLOY_AT);

  return (
    <div
      className={cn(
        "relative overflow-hidden rounded-2xl border border-border bg-surface shadow-[var(--shadow-elevated)]",
        className
      )}
      aria-label="Example StackWatch monitor"
      role="img"
    >
      {/* Window bar */}
      <div className="flex items-center justify-between gap-3 border-b border-border px-4 py-3">
        <div className="flex min-w-0 items-center gap-2.5">
          <StatusDot status="up" />
          <span className="truncate text-sm font-medium text-text">checkout-api</span>
          <span className="hidden font-mono text-xs text-subtle sm:inline">POST /v1/cart/totals</span>
        </div>
        <span className="rounded-md border border-border bg-surface-raised px-1.5 py-0.5 font-mono text-[11px] text-muted">
          production
        </span>
      </div>

      {/* Figures */}
      <div className="grid grid-cols-3 divide-x divide-border border-b border-border">
        {[
          { label: "Uptime, 30 d", value: "99.94%" },
          { label: "p95 now", value: "221 ms" },
          { label: "Interval", value: "60 s" },
        ].map((f) => (
          <div key={f.label} className="px-4 py-3">
            <p className="text-[11px] text-subtle">{f.label}</p>
            <p className="mt-1 font-mono text-[15px] text-text tabular-nums">{f.value}</p>
          </div>
        ))}
      </div>

      {/* Trace */}
      <div className="px-4 pt-4">
        <div className="mb-2 flex items-center justify-between text-[11px] text-subtle">
          <span>Response time, p95</span>
          <span className="font-mono">last 4 h</span>
        </div>
        <div className="relative">
          <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" aria-hidden="true">
            <defs>
              <linearGradient id="sw-preview-fill" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="var(--accent)" stopOpacity="0.16" />
                <stop offset="100%" stopColor="var(--accent)" stopOpacity="0" />
              </linearGradient>
            </defs>
            {[200, 400, 600, 800].map((v) => (
              <line
                key={v}
                x1={0}
                x2={W}
                y1={y(v)}
                y2={y(v)}
                stroke="var(--border)"
                strokeWidth="1"
              />
            ))}
            <line
              x1={0}
              x2={W}
              y1={y(THRESHOLD)}
              y2={y(THRESHOLD)}
              stroke="var(--status-degraded)"
              strokeWidth="1"
              strokeDasharray="4 4"
              opacity="0.8"
            />
            <line
              x1={deployX}
              x2={deployX}
              y1={4}
              y2={H}
              stroke="var(--text)"
              strokeOpacity="0.4"
              strokeWidth="1"
              strokeDasharray="2 3"
            />
            <path d={area} fill="url(#sw-preview-fill)" />
            <path
              d={line}
              fill="none"
              stroke="var(--accent)"
              strokeWidth="1.75"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
            <circle cx={x(P95.length - 1)} cy={y(P95[P95.length - 1])} r="5" fill="var(--accent)" opacity="0.18" />
            <circle cx={x(P95.length - 1)} cy={y(P95[P95.length - 1])} r="2.5" fill="var(--accent)" />
          </svg>
          <span
            className="absolute top-0 -translate-x-1/2 rounded-md border border-border bg-surface px-1.5 py-0.5 font-mono text-[10px] text-muted shadow-[var(--shadow-card)]"
            style={{ left: `${(deployX / W) * 100}%` }}
          >
            a3f9c21
          </span>
          <span
            className="absolute right-0 font-mono text-[10px] text-status-degraded"
            style={{ top: `${(y(THRESHOLD) / H) * 100 - 12}%` }}
          >
            800 ms
          </span>
        </div>
      </div>

      {/* Incident linked to the deploy */}
      <div className="m-4 space-y-3 rounded-xl border border-border bg-surface-raised/60 p-3.5">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-[13px] font-medium text-text">p95 above 800 ms for 6 minutes</p>
            <p className="mt-0.5 flex items-center gap-1.5 text-xs text-muted">
              <GitCommitHorizontal className="h-3.5 w-3.5 shrink-0 text-subtle" strokeWidth={1.5} />
              <span className="truncate">
                Started 2 min after deploy <span className="font-mono text-text">a3f9c21</span>
              </span>
            </p>
          </div>
          <span className="shrink-0 rounded-md border border-status-up/20 bg-status-up-soft px-1.5 py-0.5 text-[11px] font-medium text-status-up">
            Resolved
          </span>
        </div>
        <div className="flex items-start gap-2 border-t border-border pt-3 text-xs">
          <Lightbulb className="mt-0.5 h-3.5 w-3.5 shrink-0 text-subtle" strokeWidth={1.5} />
          <p className="text-muted">
            <span className="text-text">Likely cause:</span> a new query per cart item in{" "}
            <span className="font-mono text-text">cart/totals.ts</span>. Fix proposed as a pull request.
          </p>
        </div>
      </div>

      {/* 30-day strip */}
      <div className="hidden px-4 pb-4 sm:block">
        <div className="flex h-5 gap-[2px]">
          {UPTIME_DAYS.map((d, i) => (
            <span
              key={i}
              className={cn(
                "flex-1 rounded-[2px]",
                d === "up" ? "bg-status-up/80" : "bg-status-degraded"
              )}
            />
          ))}
        </div>
        <div className="mt-1.5 flex justify-between font-mono text-[10px] text-subtle">
          <span>30 days ago</span>
          <span>Today</span>
        </div>
      </div>
    </div>
  );
}
