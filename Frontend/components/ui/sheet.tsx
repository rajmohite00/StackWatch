"use client";

import * as React from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import { cn } from "@/lib/utils";

export const Sheet = DialogPrimitive.Root;
export const SheetTrigger = DialogPrimitive.Trigger;
export const SheetClose = DialogPrimitive.Close;

export function SheetContent({
  className,
  children,
  ...props
}: React.ComponentPropsWithoutRef<typeof DialogPrimitive.Content>) {
  return (
    <DialogPrimitive.Portal>
      <DialogPrimitive.Overlay className="sw-overlay fixed inset-0 z-50 bg-black/40 dark:bg-black/60" />
      <DialogPrimitive.Content
        className={cn(
          "sw-sheet fixed inset-y-0 left-0 z-50 flex w-72 flex-col border-r border-border bg-surface p-4 shadow-[var(--shadow-elevated)] focus:outline-none",
          className
        )}
        {...props}
      >
        <DialogPrimitive.Title className="sr-only">Navigation menu</DialogPrimitive.Title>
        <DialogPrimitive.Close
          aria-label="Close navigation"
          className="absolute top-3.5 right-3 z-10 rounded-md p-1.5 text-subtle transition-colors duration-150 hover:bg-surface-raised hover:text-text"
        >
          <X className="h-4 w-4" strokeWidth={1.75} />
        </DialogPrimitive.Close>
        {children}
      </DialogPrimitive.Content>
    </DialogPrimitive.Portal>
  );
}
