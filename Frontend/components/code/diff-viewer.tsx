"use client";

import { useState } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { DiffHunk, DiffLine, SuggestionFileDiff } from "@/lib/api/queries/suggestions";
import { cn } from "@/lib/utils";

export type DiffMode = "split" | "unified";

export type DiffViewerProps = {
  files: SuggestionFileDiff[];
  initialMode?: DiffMode;
};

type SplitPair = {
  left: DiffLine | null;
  right: DiffLine | null;
};

function pairHunkLinesForSplit(lines: DiffLine[]): SplitPair[] {
  const pairs: SplitPair[] = [];
  let idx = 0;
  while (idx < lines.length) {
    const line = lines[idx];
    if (line.type === "context") {
      pairs.push({ left: line, right: line });
      idx += 1;
      continue;
    }
    const dels: DiffLine[] = [];
    while (idx < lines.length && lines[idx].type === "del") {
      dels.push(lines[idx]);
      idx += 1;
    }
    const adds: DiffLine[] = [];
    while (idx < lines.length && lines[idx].type === "add") {
      adds.push(lines[idx]);
      idx += 1;
    }
    const count = Math.max(dels.length, adds.length);
    for (let i = 0; i < count; i += 1) {
      pairs.push({
        left: dels[i] ?? null,
        right: adds[i] ?? null,
      });
    }
  }
  return pairs;
}

function UnifiedHunkTable({ hunk }: { hunk: DiffHunk }) {
  return (
    <div className="border-t border-border first:border-t-0">
      <div className="bg-background px-3 py-1 font-mono text-[11px] text-muted">
        @@ -{hunk.old_start},{hunk.old_lines} +{hunk.new_start},{hunk.new_lines} @@
      </div>
      <div className="overflow-x-auto font-mono text-xs leading-6">
        {hunk.lines.map((line, idx) => (
          <div
            key={idx}
            className={cn(
              "flex min-w-max items-stretch",
              line.type === "add" && "bg-[var(--diff-add-bg)]",
              line.type === "del" && "bg-[var(--diff-del-bg)]"
            )}
          >
            <span className="w-10 shrink-0 select-none border-r border-border px-2 text-right text-[11px] text-muted tabular-nums">
              {line.old_no ?? ""}
            </span>
            <span className="w-10 shrink-0 select-none border-r border-border px-2 text-right text-[11px] text-muted tabular-nums">
              {line.new_no ?? ""}
            </span>
            <span className="w-5 shrink-0 select-none text-center text-muted">
              {line.type === "add" ? "+" : line.type === "del" ? "-" : " "}
            </span>
            <span className="whitespace-pre pr-4 text-text">{line.text || " "}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

function SplitHunkTable({ hunk }: { hunk: DiffHunk }) {
  const pairs = pairHunkLinesForSplit(hunk.lines);
  return (
    <div className="border-t border-border first:border-t-0">
      <div className="bg-background px-3 py-1 font-mono text-[11px] text-muted">
        @@ -{hunk.old_start},{hunk.old_lines} +{hunk.new_start},{hunk.new_lines} @@
      </div>
      <div className="divide-y divide-border/50 overflow-x-auto font-mono text-xs leading-6">
        {pairs.map((pair, idx) => (
          <div key={idx} className="grid grid-cols-2">
            <div
              className={cn(
                "flex min-w-0 border-r border-border",
                pair.left?.type === "del" && "bg-[var(--diff-del-bg)]",
                !pair.left && "bg-background/60"
              )}
            >
              <span className="w-10 shrink-0 select-none border-r border-border px-2 text-right text-[11px] text-muted tabular-nums">
                {pair.left?.old_no ?? ""}
              </span>
              <span className="w-5 shrink-0 select-none text-center text-muted">
                {pair.left?.type === "del" ? "-" : " "}
              </span>
              <span className="overflow-x-auto whitespace-pre pr-2 text-text">
                {pair.left ? pair.left.text || " " : ""}
              </span>
            </div>

            <div
              className={cn(
                "flex min-w-0",
                pair.right?.type === "add" && "bg-[var(--diff-add-bg)]",
                !pair.right && "bg-background/60"
              )}
            >
              <span className="w-10 shrink-0 select-none border-r border-border px-2 text-right text-[11px] text-muted tabular-nums">
                {pair.right?.new_no ?? ""}
              </span>
              <span className="w-5 shrink-0 select-none text-center text-muted">
                {pair.right?.type === "add" ? "+" : " "}
              </span>
              <span className="overflow-x-auto whitespace-pre pr-2 text-text">
                {pair.right ? pair.right.text || " " : ""}
              </span>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

export function DiffViewer({ files, initialMode = "unified" }: DiffViewerProps) {
  const [selectedIndex, setSelectedIndex] = useState(0);
  const [mode, setMode] = useState<DiffMode>(initialMode);

  if (files.length === 0) {
    return (
      <div className="rounded-lg border border-border bg-surface p-6 text-sm text-muted">
        No diff hunks available for this suggestion.
      </div>
    );
  }

  const activeFile = files[selectedIndex] ?? files[0];

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap gap-1.5" role="tablist" aria-label="Modified files">
          {files.map((file, idx) => (
            <button
              key={file.path}
              type="button"
              role="tab"
              aria-selected={idx === selectedIndex}
              onClick={() => setSelectedIndex(idx)}
              className={cn(
                "inline-flex items-center gap-2 rounded-md border px-2.5 py-1 font-mono text-xs transition-colors",
                idx === selectedIndex
                  ? "border-accent bg-accent/10 text-text"
                  : "border-border bg-surface text-muted hover:text-text"
              )}
            >
              <span>{file.path}</span>
              <span className="text-status-up">+{file.additions}</span>
              <span className="text-status-down">-{file.deletions}</span>
            </button>
          ))}
        </div>

        <div className="hidden items-center gap-1 sm:flex" role="group" aria-label="Diff view mode">
          <Button
            type="button"
            size="sm"
            variant={mode === "unified" ? "default" : "outline"}
            onClick={() => setMode("unified")}
          >
            Unified
          </Button>
          <Button
            type="button"
            size="sm"
            variant={mode === "split" ? "default" : "outline"}
            onClick={() => setMode("split")}
          >
            Split
          </Button>
        </div>
      </div>

      <div className="overflow-hidden rounded-lg border border-border bg-surface">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border bg-background px-3 py-2">
          <span className="font-mono text-xs font-medium text-text">{activeFile.path}</span>
          <div className="flex items-center gap-2 text-xs">
            <Badge variant="success">+{activeFile.additions}</Badge>
            <Badge variant="destructive">-{activeFile.deletions}</Badge>
          </div>
        </div>

        {/* Mobile always uses unified view (<640px) per design guide */}
        <div className="sm:hidden">
          {activeFile.hunks.map((hunk, idx) => (
            <UnifiedHunkTable key={idx} hunk={hunk} />
          ))}
        </div>

        <div className="hidden sm:block">
          {activeFile.hunks.map((hunk, idx) =>
            mode === "split" ? (
              <SplitHunkTable key={idx} hunk={hunk} />
            ) : (
              <UnifiedHunkTable key={idx} hunk={hunk} />
            )
          )}
        </div>
      </div>
    </div>
  );
}
