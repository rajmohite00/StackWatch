"use client";

export type SparklineProps = {
  points: number[];
};

export function Sparkline({ points }: SparklineProps) {
  if (points.length < 2) {
    return <span className="text-xs text-muted">—</span>;
  }
  const width = 88;
  const height = 24;
  const min = Math.min(...points);
  const max = Math.max(...points);
  const span = Math.max(1, max - min);

  const coords = points
    .map((val, idx) => {
      const x = (idx / (points.length - 1)) * width;
      const y = height - 2 - ((val - min) / span) * (height - 4);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");

  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden="true">
      <polyline fill="none" stroke="var(--accent)" strokeWidth="1.5" points={coords} />
    </svg>
  );
}
