import type { LucideIcon } from "lucide-react";

export type EmptyStateProps = {
  icon?: LucideIcon;
  title: string;
  description: string;
  action?: React.ReactNode;
};

export function EmptyState({ icon: Icon, title, description, action }: EmptyStateProps) {
  return (
    <div className="sw-fade-in flex flex-col items-center justify-center rounded-xl border border-dashed border-border-strong bg-surface px-6 py-12 text-center">
      {Icon && (
        <div className="mb-4 flex h-10 w-10 items-center justify-center rounded-xl border border-border bg-surface-raised text-subtle">
          <Icon className="h-[18px] w-[18px]" strokeWidth={1.5} />
        </div>
      )}
      <h3 className="text-[15px] font-medium text-text">{title}</h3>
      <p className="mt-1.5 max-w-sm text-sm leading-5 text-muted">{description}</p>
      {action && <div className="mt-5">{action}</div>}
    </div>
  );
}
