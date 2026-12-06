import { AlertCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api/errors";

export type ErrorStateProps = {
  error: unknown;
  onRetry?: () => void;
};

export function ErrorState({ error, onRetry }: ErrorStateProps) {
  const apiErr = error instanceof ApiError ? error : null;
  const message =
    apiErr?.message || (error instanceof Error ? error.message : "Unable to load data.");

  return (
    <div
      role="alert"
      className="flex flex-col items-start gap-3 rounded-lg border border-status-down/30 bg-surface p-5"
    >
      <div className="flex items-center gap-2 text-sm font-medium text-status-down">
        <AlertCircle className="h-4 w-4" />
        <span>{message}</span>
      </div>
      {apiErr?.requestId && (
        <p className="font-mono text-xs text-muted">Request ID: {apiErr.requestId}</p>
      )}
      {onRetry && (
        <Button type="button" variant="outline" size="sm" onClick={onRetry}>
          Try again
        </Button>
      )}
    </div>
  );
}
