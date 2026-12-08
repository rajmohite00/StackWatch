"use client";

export type SparklineProps = {
  points: number[];
};

export function Sparkline({ points }: SparklineProps) {
  if (points.length < 2) {
    return <span className="text-xs text-muted">—</span>;
  }
  const width = 88;
  const height = 28;
  const min = Math.min(...points);
  const max = Math.max(...points);
  const span = Math.max(1, max - min);

  const coords = points
    .map((val, idx) => {
      const x = (idx / (points.length - 1)) * width;
      const y = height - 4 - ((val - min) / span) * (height - 8);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");

  // Build fill polygon by closing at bottom
  const firstX = "0";
  const lastX = width.toFixed(1);
  const bottomY = (height - 2).toFixed(1);
  const firstY = points.length > 0 ? (height - 4 - ((points[0] - min) / span) * (height - 8)).toFixed(1) : bottomY;
  const lastYVal = points.length > 0 ? (height - 4 - ((points[points.length - 1] - min) / span) * (height - 8)).toFixed(1) : bottomY;

  const fillPath = `${firstX},${firstY} ${coords} ${lastX},${lastYVal} ${lastX},${bottomY} ${firstX},${bottomY}`;

  const gradId = "sp-grad";

  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden="true">
      <defs>
        <linearGradient id={gradId} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="var(--accent)" stopOpacity="0.2" />
          <stop offset="100%" stopColor="var(--accent)" stopOpacity="0" />
        </linearGradient>
      </defs>
      <polygon fill={`url(#${gradId})`} points={fillPath} />
      <polyline fill="none" stroke="var(--accent)" strokeWidth="1.5" strokeLinejoin="round" strokeLinecap="round" points={coords} />
    </svg>
  );
}
