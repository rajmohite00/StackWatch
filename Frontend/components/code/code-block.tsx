"use client";

import { CopyButton } from "@/components/feedback/copy-button";

export type CodeBlockProps = {
  code: string;
  startLine?: number;
  title?: string;
};

export function CodeBlock({ code, startLine = 1, title }: CodeBlockProps) {
  const lines = code.split("\n");

  return (
    <div className="overflow-hidden rounded-lg border border-border bg-surface">
      <div className="flex items-center justify-between border-b border-border bg-background px-3 py-1.5">
        <span className="font-mono text-xs text-muted">{title ?? "Snippet"}</span>
        <CopyButton value={code} />
      </div>
      <div className="overflow-x-auto p-3 font-mono text-xs leading-relaxed">
        {lines.map((line, idx) => (
          <div key={idx} className="flex gap-4">
            <span className="w-8 shrink-0 select-none text-right text-muted tabular-nums">
              {startLine + idx}
            </span>
            <span className="whitespace-pre text-text">{line || " "}</span>
          </div>
        ))}
      </div>
    </div>
  );
}
