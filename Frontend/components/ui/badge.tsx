import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const badgeVariants = cva(
  "inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-xs font-medium",
  {
    variants: {
      variant: {
        default: "border-border bg-background text-text",
        secondary: "border-border bg-surface text-muted",
        destructive: "border-status-down/30 bg-status-down/10 text-status-down",
        success: "border-status-up/30 bg-status-up/10 text-status-up",
        warning: "border-status-degraded/30 bg-status-degraded/10 text-status-degraded",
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
