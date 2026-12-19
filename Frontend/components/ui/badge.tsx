import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center gap-1.5 whitespace-nowrap rounded-md border px-2 py-0.5 text-xs font-medium leading-4",
  {
    variants: {
      variant: {
        default: "border-border bg-surface-raised text-text",
        secondary: "border-border bg-surface text-muted",
        destructive: "border-status-down/20 bg-status-down-soft text-status-down",
        success: "border-status-up/20 bg-status-up-soft text-status-up",
        warning: "border-status-degraded/20 bg-status-degraded-soft text-status-degraded",
      },
    },
    defaultVariants: {
      variant: "default",
    },
  }
);

export type BadgeProps = React.HTMLAttributes<HTMLSpanElement> & VariantProps<typeof badgeVariants>;

export function Badge({ className, variant, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ variant }), className)} {...props} />;
}
