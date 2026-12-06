"use client";

import { ChevronDown, ChevronRight, FileSearch } from "lucide-react";
import { useState } from "react";
import { Badge } from "@/components/ui/badge";
import type { EvidenceItem } from "@/lib/api/queries/ai";
import { cn } from "@/lib/utils";

export type EvidenceListProps = {
  evidence: EvidenceItem[];
  highlightedId?: string | null;
};

export function EvidenceList({ evidence, highlightedId }: EvidenceListProps) {
  const [expandedIds, setExpandedIds] = useState<Record<string, boolean>>({});

  if (evidence.length === 0) {
    return (
      <p className="text-xs text-muted">
        No curated evidence snapshot was stored for this analysis.
      </p>
    );
  }

  function toggleItem(id: string) {
    setExpandedIds((prev) => ({ ...prev, [id]: !prev[id] }));
  }

  return (
    <div className="space-y-2">
      <div className="flex items-center gap-2 text-xs font-medium uppercase tracking-wider text-muted">
        <FileSearch className="h-3.5 w-3.5" />
        <span>Evidence bundle ({evidence.length} items)</span>
      </div>

      <div className="divide-y divide-border rounded-lg border border-border bg-background">
        {evidence.map((item) => {
          const isHighlighted = highlightedId === item.id;
          const isOpen = Boolean(expandedIds[item.id]) || isHighlighted;

          return (
            <div
              key={item.id}
              id={`evidence-${item.id}`}
              className={cn(
                "transition-colors",
                isHighlighted && "bg-accent/5 ring-1 ring-inset ring-accent/40"
              )}
            >
              <button
                type="button"
                onClick={() => toggleItem(item.id)}
                className="flex w-full items-center justify-between gap-3 px-3 py-2.5 text-left text-xs hover:bg-surface"
                aria-expanded={isOpen}
              >
                <div className="flex min-w-0 items-center gap-2">
                  {isOpen ? (
                    <ChevronDown className="h-3.5 w-3.5 shrink-0 text-muted" />
                  ) : (
                    <ChevronRight className="h-3.5 w-3.5 shrink-0 text-muted" />
                  )}
                  <Badge variant="secondary" className="font-mono text-[11px]">
                    {item.id}
                  </Badge>
                  <span className="truncate font-medium text-text">{item.title}</span>
                </div>
                <span className="shrink-0 font-mono text-[11px] text-muted">{item.kind}</span>
              </button>

              {isOpen && (
                <div className="border-t border-border bg-surface px-3 py-2.5">
                  <pre className="max-h-64 overflow-auto whitespace-pre-wrap break-words font-mono text-[11px] leading-relaxed text-muted">
                    {JSON.stringify(item.data, null, 2)}
                  </pre>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
