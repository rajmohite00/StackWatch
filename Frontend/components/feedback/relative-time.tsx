import { formatAbsoluteTime, formatRelativeTime } from "@/lib/format/time";

export type RelativeTimeProps = {
  value: string | Date;
};

export function RelativeTime({ value }: RelativeTimeProps) {
  return (
    <time dateTime={typeof value === "string" ? value : value.toISOString()} title={formatAbsoluteTime(value)}>
      {formatRelativeTime(value)}
    </time>
  );
}
