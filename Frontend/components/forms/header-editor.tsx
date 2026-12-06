"use client";

import { Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { MonitorHeaderInput } from "@/lib/api/queries/monitors";

export type HeaderEditorProps = {
  headers: MonitorHeaderInput[];
  onChange: (next: MonitorHeaderInput[]) => void;
};

export function HeaderEditor({ headers, onChange }: HeaderEditorProps) {
  function addRow() {
    if (headers.length >= 20) return;
    onChange([...headers, { name: "", value: "" }]);
  }

  function updateRow(idx: number, patch: Partial<MonitorHeaderInput>) {
    const next = headers.map((item, i) => (i === idx ? { ...item, ...patch } : item));
    onChange(next);
  }

  function removeRow(idx: number) {
    onChange(headers.filter((_, i) => i !== idx));
  }

  return (
    <div className="space-y-2">
      {headers.map((header, idx) => (
        <div key={idx} className="flex items-center gap-2">
          <Input
            aria-label={`Header ${idx + 1} name`}
            placeholder="Authorization"
            value={header.name}
            onChange={(e) => updateRow(idx, { name: e.target.value })}
          />
          <Input
            aria-label={`Header ${idx + 1} value`}
            placeholder={header.value === null ? "•••••• (unchanged)" : "Bearer ..."}
            value={header.value ?? ""}
            onChange={(e) => updateRow(idx, { value: e.target.value })}
          />
          <Button
            type="button"
            variant="ghost"
            size="icon"
            aria-label="Remove header"
            onClick={() => removeRow(idx)}
          >
            <Trash2 className="h-4 w-4" />
          </Button>
        </div>
      ))}
      {headers.length < 20 && (
        <Button type="button" variant="outline" size="sm" onClick={addRow}>
          <Plus className="h-3.5 w-3.5" />
          <span>Add header</span>
        </Button>
      )}
    </div>
  );
}
