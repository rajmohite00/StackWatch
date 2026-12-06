export function formatUptimePct(value: number | null | undefined): string {
  if (value === null || value === undefined) {
    return "No data";
  }
  return `${value.toFixed(2)}%`;
}

export function formatCount(value: number): string {
  return new Intl.NumberFormat("en-US").format(value);
}
