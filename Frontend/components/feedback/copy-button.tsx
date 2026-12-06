"use client";

import { Check, Copy } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useCopyToClipboard } from "@/hooks/use-copy-to-clipboard";

export type CopyButtonProps = {
  value: string;
  label?: string;
};

export function CopyButton({ value, label = "Copy" }: CopyButtonProps) {
  const { copied, copy } = useCopyToClipboard();

  return (
    <Button type="button" variant="outline" size="sm" onClick={() => void copy(value)}>
      {copied ? <Check className="h-3.5 w-3.5 text-status-up" /> : <Copy className="h-3.5 w-3.5" />}
      <span>{copied ? "Copied" : label}</span>
    </Button>
  );
}
