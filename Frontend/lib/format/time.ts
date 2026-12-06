import { format, formatDistanceToNow } from "date-fns";

export function formatAbsoluteTime(iso: string | Date): string {
  const date = typeof iso === "string" ? new Date(iso) : iso;
  return format(date, "MMM d, yyyy HH:mm:ss");
}

export function formatRelativeTime(iso: string | Date): string {
  const date = typeof iso === "string" ? new Date(iso) : iso;
  return formatDistanceToNow(date, { addSuffix: true });
}
