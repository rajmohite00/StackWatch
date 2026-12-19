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
      className="sw-fade-in flex flex-col items-start gap-3 rounded-xl border border-status-down/25 bg-status-down-soft/60 p-5"
    >
      <div className="flex items-start gap-2.5 text-sm text-text">
        <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-status-down" strokeWidth={1.75} />
        <span>{message}</span>
      </div>
      {apiErr?.requestId && (
        <p className="pl-[26px] font-mono text-xs text-subtle">Request ID {apiErr.requestId}</p>
      )}
      {onRetry && (
        <div className="pl-[26px]">
          <Button type="button" variant="outline" size="sm" onClick={onRetry}>
            Try again
          </Button>
        </div>
      )}
    </div>
  );
}
