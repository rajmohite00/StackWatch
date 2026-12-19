"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

export type TypedConfirmDialogProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description: string;
  expectedText: string;
  confirmLabel: string;
  loading?: boolean;
  onConfirm: () => Promise<void> | void;
};

export function TypedConfirmDialog({
  open,
  onOpenChange,
  title,
  description,
  expectedText,
  confirmLabel,
  loading = false,
  onConfirm,
}: TypedConfirmDialogProps) {
  const [value, setValue] = useState("");
  const matches = value.trim() === expectedText;

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) setValue("");
        onOpenChange(next);
      }}
    >
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription>{description}</DialogDescription>
        </DialogHeader>
        <div className="mt-4 space-y-3">
          <div className="space-y-1.5">
            <Label htmlFor="typed-confirm-input">
              Type <span className="font-mono font-semibold">{expectedText}</span> to confirm
            </Label>
            <Input
              id="typed-confirm-input"
              value={value}
              onChange={(e) => setValue(e.target.value)}
              placeholder={expectedText}
              autoComplete="off"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button
              type="button"
              variant="destructive"
              disabled={!matches || loading}
              onClick={() => void onConfirm()}
            >
              {loading && <Spinner />}
              {loading ? "Processing…" : confirmLabel}
            </Button>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  );
}
