"use client";

import { Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { MonitorAssertion } from "@/lib/api/queries/monitors";

export type AssertionEditorProps = {
  assertions: MonitorAssertion[];
  onChange: (next: MonitorAssertion[]) => void;
};

const ASSERTION_TYPES: { value: MonitorAssertion["type"]; label: string }[] = [
  { value: "body_contains", label: "Body contains" },
  { value: "body_not_contains", label: "Body does not contain" },
  { value: "json_path_exists", label: "JSONPath exists" },
  { value: "json_path_equals", label: "JSONPath equals" },
  { value: "header_equals", label: "Header equals" },
  { value: "response_time_below", label: "Response time below (ms)" },
];

export function AssertionEditor({ assertions, onChange }: AssertionEditorProps) {
  function addRow() {
    if (assertions.length >= 10) return;
    onChange([...assertions, { type: "body_contains", value: "" }]);
  }

  function updateRow(idx: number, nextRow: MonitorAssertion) {
    onChange(assertions.map((item, i) => (i === idx ? nextRow : item)));
  }

  function removeRow(idx: number) {
    onChange(assertions.filter((_, i) => i !== idx));
  }

  return (
    <div className="space-y-2">
      {assertions.map((item, idx) => {
        const needsPath = item.type === "json_path_exists" || item.type === "json_path_equals";
        const needsName = item.type === "header_equals";
        const needsValue = item.type !== "json_path_exists";
        return (
          <div key={idx} className="flex flex-wrap items-center gap-2 rounded-lg border border-border p-2.5">
            <select
              aria-label={`Assertion ${idx + 1} type`}
              value={item.type}
              onChange={(e) => {
                const nextType = e.target.value as MonitorAssertion["type"];
                updateRow(idx, {
                  type: nextType,
                  path: nextType.startsWith("json_path") ? "$.status" : undefined,
                  name: nextType === "header_equals" ? "Content-Type" : undefined,
                  value: nextType === "response_time_below" ? 800 : nextType === "json_path_exists" ? undefined : "",
                });
              }}
              className="h-9 rounded-lg border border-border-strong bg-surface px-2.5 text-sm"
            >
              {ASSERTION_TYPES.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>

            {needsPath && (
              <Input
                className="min-w-[140px] flex-1"
                placeholder="$.status"
                value={item.path ?? ""}
                onChange={(e) => updateRow(idx, { ...item, path: e.target.value })}
              />
            )}
            {needsName && (
              <Input
                className="min-w-[140px] flex-1"
                placeholder="Header name"
                value={item.name ?? ""}
                onChange={(e) => updateRow(idx, { ...item, name: e.target.value })}
              />
            )}
            {needsValue && (
              <Input
                className="min-w-[140px] flex-1"
                type={item.type === "response_time_below" ? "number" : "text"}
                placeholder={item.type === "response_time_below" ? "800" : "Expected value"}
                value={item.value !== null && item.value !== undefined ? String(item.value) : ""}
                onChange={(e) => {
                  const raw = e.target.value;
                  updateRow(idx, {
                    ...item,
                    value: item.type === "response_time_below" ? Number(raw || 0) : raw,
                  });
                }}
              />
            )}
            <Button
              type="button"
              variant="ghost"
              size="icon"
              aria-label="Remove assertion"
              onClick={() => removeRow(idx)}
            >
              <Trash2 className="h-4 w-4" />
            </Button>
          </div>
        );
      })}
      {assertions.length < 10 && (
        <Button type="button" variant="outline" size="sm" onClick={addRow}>
          <Plus className="h-3.5 w-3.5" />
          <span>Add assertion</span>
        </Button>
      )}
    </div>
  );
}
