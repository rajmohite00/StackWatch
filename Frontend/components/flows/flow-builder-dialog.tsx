"use client";

import { useEffect, useState } from "react";
import { ArrowDown, ArrowUp, Plus, ShieldCheck, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import {
  createUserFlow,
  FLOW_INTERVAL_OPTIONS,
  STEP_TYPE_LABELS,
  updateUserFlow,
  type FlowStepInput,
  type FlowStepType,
  type UserFlowDetailRead,
} from "@/lib/api/queries/flows";

const NEEDS_SELECTOR: Set<FlowStepType> = new Set([
  "click",
  "enter_text",
  "select_option",
  "wait_for_element",
  "verify_element_exists",
]);
const NEEDS_VALUE: Set<FlowStepType> = new Set(["navigate", "enter_text", "select_option"]);
const NEEDS_EXPECTED: Set<FlowStepType> = new Set([
  "verify_text",
  "verify_url",
  "verify_page_loaded",
]);

function defaultStep(): FlowStepInput {
  return {
    name: "Open homepage",
    step_type: "navigate",
    selector: "",
    value: "/",
    expected_value: "",
    timeout_ms: 10000,
    config: {},
  };
}

type SecretRow = { key: string; value: string };

export function FlowBuilderDialog({
  open,
  onOpenChange,
  projectId,
  existingFlow,
  defaultBaseUrl,
  onSaved,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  projectId: string;
  existingFlow?: UserFlowDetailRead | null;
  defaultBaseUrl?: string;
  onSaved: () => void;
}) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [baseUrl, setBaseUrl] = useState(defaultBaseUrl || "https://");
  const [startPath, setStartPath] = useState("/");
  const [scheduleEnabled, setScheduleEnabled] = useState(true);
  const [intervalSeconds, setIntervalSeconds] = useState(1800);
  const [blockHeavyAssets, setBlockHeavyAssets] = useState(true);
  const [confirmedTestEnv, setConfirmedTestEnv] = useState(true);
  const [steps, setSteps] = useState<FlowStepInput[]>([defaultStep()]);
  const [secretRows, setSecretRows] = useState<SecretRow[]>([]);
  const [removedSecretKeys, setRemovedSecretKeys] = useState<string[]>([]);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    if (!open) return;
    if (existingFlow) {
      setName(existingFlow.name);
      setDescription(existingFlow.description || "");
      setBaseUrl(existingFlow.base_url);
      setStartPath(existingFlow.start_path);
      setScheduleEnabled(existingFlow.schedule_enabled);
      setIntervalSeconds(existingFlow.interval_seconds);
      setBlockHeavyAssets(existingFlow.block_heavy_assets);
      setConfirmedTestEnv(existingFlow.is_test_environment_confirmed);
      setSteps(
        existingFlow.steps.length > 0
          ? existingFlow.steps.map((s) => ({
              name: s.name,
              step_type: s.step_type,
              selector: s.selector || "",
              value: s.value || "",
              expected_value: s.expected_value || "",
              timeout_ms: s.timeout_ms,
              config: s.config || {},
            }))
          : [defaultStep()]
      );
      setSecretRows([]);
      setRemovedSecretKeys([]);
    } else {
      setName("");
      setDescription("");
      setBaseUrl(defaultBaseUrl || "https://");
      setStartPath("/");
      setScheduleEnabled(true);
      setIntervalSeconds(1800);
      setBlockHeavyAssets(true);
      setConfirmedTestEnv(true);
      setSteps([
        defaultStep(),
        {
          name: "Verify page loaded",
          step_type: "verify_page_loaded",
          selector: "",
          value: "",
          expected_value: "",
          timeout_ms: 10000,
          config: {},
        },
      ]);
      setSecretRows([]);
      setRemovedSecretKeys([]);
    }
  }, [open, existingFlow, defaultBaseUrl]);

  const updateStep = (index: number, patch: Partial<FlowStepInput>) => {
    setSteps((prev) => prev.map((step, i) => (i === index ? { ...step, ...patch } : step)));
  };

  const moveStep = (index: number, direction: -1 | 1) => {
    const target = index + direction;
    if (target < 0 || target >= steps.length) return;
    setSteps((prev) => {
      const next = [...prev];
      const temp = next[index];
      next[index] = next[target];
      next[target] = temp;
      return next;
    });
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim() || !baseUrl.trim()) {
      toast.error("Please enter a flow name and website URL.");
      return;
    }
    if (!confirmedTestEnv) {
      toast.error("Please confirm this flow runs on an authorized / test environment.");
      return;
    }

    const cleanedSteps: FlowStepInput[] = steps.map((s) => ({
      name: s.name.trim() || STEP_TYPE_LABELS[s.step_type],
      step_type: s.step_type,
      selector: s.selector?.trim() || null,
      value: s.value !== undefined && s.value !== "" ? s.value : null,
      expected_value: s.expected_value?.trim() || null,
      timeout_ms: s.timeout_ms || 10000,
      config: s.config || {},
    }));

    const secrets: Record<string, string> = {};
    for (const row of secretRows) {
      const k = row.key.trim().toUpperCase();
      if (k && row.value) {
        secrets[k] = row.value;
      }
    }

    setSubmitting(true);
    try {
      if (existingFlow) {
        await updateUserFlow(existingFlow.id, {
          name: name.trim(),
          description: description.trim() || null,
          base_url: baseUrl.trim(),
          start_path: startPath.trim() || "/",
          schedule_enabled: scheduleEnabled,
          interval_seconds: intervalSeconds,
          block_heavy_assets: blockHeavyAssets,
          is_test_environment_confirmed: confirmedTestEnv,
          steps: cleanedSteps,
          ...(Object.keys(secrets).length > 0 ? { secrets } : {}),
          ...(removedSecretKeys.length > 0 ? { remove_secret_keys: removedSecretKeys } : {}),
        });
        toast.success("User flow updated.");
      } else {
        await createUserFlow(projectId, {
          name: name.trim(),
          description: description.trim() || null,
          base_url: baseUrl.trim(),
          start_path: startPath.trim() || "/",
          schedule_enabled: scheduleEnabled,
          interval_seconds: intervalSeconds,
          timeout_ms: 60000,
          block_heavy_assets: blockHeavyAssets,
          is_test_environment_confirmed: confirmedTestEnv,
          steps: cleanedSteps,
          ...(Object.keys(secrets).length > 0 ? { secrets } : {}),
        });
        toast.success("User flow created.");
      }
      onSaved();
      onOpenChange(false);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Failed to save user flow.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90vh] max-w-3xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{existingFlow ? "Edit User Flow" : "Create User Flow"}</DialogTitle>
          <DialogDescription>
            Define the step-by-step browser journey StackWatch should test automatically.
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={handleSubmit} className="space-y-5">
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="flow-name">Flow name</Label>
              <Input
                id="flow-name"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. Login Flow"
                required
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="flow-interval">Schedule interval</Label>
              <select
                id="flow-interval"
                value={String(intervalSeconds)}
                onChange={(e) => setIntervalSeconds(Number(e.target.value))}
                className="flex h-9 w-full rounded-lg border border-border bg-surface px-3 py-1 text-sm text-text shadow-xs transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              >
                {FLOW_INTERVAL_OPTIONS.map((opt) => (
                  <option key={opt.value} value={String(opt.value)}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-3">
            <div className="space-y-1.5 sm:col-span-2">
              <Label htmlFor="flow-url">Authorized website URL</Label>
              <Input
                id="flow-url"
                value={baseUrl}
                onChange={(e) => setBaseUrl(e.target.value)}
                placeholder="https://app.example.com"
                required
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="flow-start-path">Start path</Label>
              <Input
                id="flow-start-path"
                value={startPath}
                onChange={(e) => setStartPath(e.target.value)}
                placeholder="/login"
              />
            </div>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="flow-desc">Description (optional)</Label>
            <Textarea
              id="flow-desc"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Verifies test user can sign in and reach dashboard."
              rows={2}
            />
          </div>

          <div className="flex flex-wrap items-center gap-6 rounded-lg border border-border bg-surface-raised p-3 text-sm">
            <label className="flex items-center gap-2">
              <Switch checked={scheduleEnabled} onCheckedChange={setScheduleEnabled} />
              <span>Enable scheduled monitoring</span>
            </label>
            <label className="flex items-center gap-2">
              <Switch checked={blockHeavyAssets} onCheckedChange={setBlockHeavyAssets} />
              <span>Fast mode (block images/fonts/media)</span>
            </label>
          </div>

          {/* Steps Builder */}
          <div className="space-y-3">
            <div className="flex items-center justify-between">
              <Label>Journey steps ({steps.length})</Label>
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() =>
                  setSteps((prev) => [
                    ...prev,
                    {
                      name: `Step ${prev.length + 1}`,
                      step_type: "click",
                      selector: "",
                      value: "",
                      expected_value: "",
                      timeout_ms: 10000,
                      config: {},
                    },
                  ])
                }
              >
                <Plus className="mr-1 h-3.5 w-3.5" />
                Add step
              </Button>
            </div>

            <div className="space-y-2.5">
              {steps.map((step, idx) => (
                <div
                  key={idx}
                  className="rounded-lg border border-border bg-surface p-3 space-y-2.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-xs font-medium text-muted tabular-nums">
                      Step {idx + 1}
                    </span>
                    <div className="flex items-center gap-1">
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon"
                        className="h-7 w-7"
                        disabled={idx === 0}
                        onClick={() => moveStep(idx, -1)}
                        aria-label="Move step up"
                      >
                        <ArrowUp className="h-3.5 w-3.5" />
                      </Button>
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon"
                        className="h-7 w-7"
                        disabled={idx === steps.length - 1}
                        onClick={() => moveStep(idx, 1)}
                        aria-label="Move step down"
                      >
                        <ArrowDown className="h-3.5 w-3.5" />
                      </Button>
                      <Button
                        type="button"
                        variant="ghost"
                        size="icon"
                        className="h-7 w-7 text-status-down"
                        disabled={steps.length <= 1}
                        onClick={() =>
                          setSteps((prev) => prev.filter((_, i) => i !== idx))
                        }
                        aria-label="Remove step"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </Button>
                    </div>
                  </div>

                  <div className="grid gap-2.5 sm:grid-cols-2">
                    <Input
                      value={step.name}
                      onChange={(e) => updateStep(idx, { name: e.target.value })}
                      placeholder="Step label"
                    />
                    <select
                      value={step.step_type}
                      onChange={(e) =>
                        updateStep(idx, { step_type: e.target.value as FlowStepType })
                      }
                      aria-label={`Step ${idx + 1} type`}
                      className="flex h-9 w-full rounded-lg border border-border bg-surface px-3 py-1 text-sm text-text shadow-xs transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                    >
                      {(Object.keys(STEP_TYPE_LABELS) as FlowStepType[]).map((t) => (
                        <option key={t} value={t}>
                          {STEP_TYPE_LABELS[t]}
                        </option>
                      ))}
                    </select>
                  </div>

                  {(NEEDS_SELECTOR.has(step.step_type) ||
                    step.step_type === "verify_text") && (
                    <Input
                      value={step.selector || ""}
                      onChange={(e) => updateStep(idx, { selector: e.target.value })}
                      placeholder={
                        step.step_type === "verify_text"
                          ? "Optional CSS selector (blank = whole page)"
                          : "CSS selector (e.g. #email, button[type='submit'])"
                      }
                      className="font-mono text-xs"
                    />
                  )}

                  {NEEDS_VALUE.has(step.step_type) && (
                    <Input
                      value={step.value || ""}
                      onChange={(e) => updateStep(idx, { value: e.target.value })}
                      placeholder={
                        step.step_type === "navigate"
                          ? "Path or URL (e.g. /login)"
                          : "Value (use {{secret.TEST_EMAIL}} for encrypted variables)"
                      }
                      className="font-mono text-xs"
                    />
                  )}

                  {NEEDS_EXPECTED.has(step.step_type) && (
                    <Input
                      value={step.expected_value || ""}
                      onChange={(e) =>
                        updateStep(idx, { expected_value: e.target.value })
                      }
                      placeholder={
                        step.step_type === "verify_url"
                          ? "Expected URL part (e.g. /dashboard)"
                          : step.step_type === "verify_page_loaded"
                            ? "Optional expected page title"
                            : "Expected text on page"
                      }
                      className="font-mono text-xs"
                    />
                  )}
                </div>
              ))}
            </div>
          </div>

          {/* Encrypted test variables */}
          <div className="space-y-2.5 rounded-lg border border-border bg-surface-raised p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <p className="flex items-center gap-1.5 text-sm font-medium text-text">
                  <ShieldCheck className="h-4 w-4 text-accent" />
                  Encrypted Test Variables (optional)
                </p>
                <p className="text-xs text-muted">
                  Use dedicated test accounts only. Reference with{" "}
                  <code className="font-mono">{"{{secret.KEY}}"}</code>. Values are write-only
                  and never shown again.
                </p>
              </div>
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => setSecretRows((prev) => [...prev, { key: "", value: "" }])}
              >
                <Plus className="mr-1 h-3.5 w-3.5" />
                Add variable
              </Button>
            </div>

            {existingFlow && existingFlow.secret_keys.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {existingFlow.secret_keys
                  .filter((k) => !removedSecretKeys.includes(k))
                  .map((k) => (
                    <span
                      key={k}
                      className="inline-flex items-center gap-1 rounded-md border border-border bg-surface px-2 py-0.5 font-mono text-xs"
                    >
                      {k}
                      <button
                        type="button"
                        className="text-status-down hover:underline"
                        onClick={() => setRemovedSecretKeys((prev) => [...prev, k])}
                      >
                        ×
                      </button>
                    </span>
                  ))}
              </div>
            )}

            {secretRows.map((row, i) => (
              <div key={i} className="grid gap-2 sm:grid-cols-[1fr_1fr_auto]">
                <Input
                  value={row.key}
                  onChange={(e) =>
                    setSecretRows((prev) =>
                      prev.map((r, idx) =>
                        idx === i ? { ...r, key: e.target.value.toUpperCase() } : r
                      )
                    )
                  }
                  placeholder="KEY (e.g. TEST_EMAIL)"
                  className="font-mono text-xs"
                />
                <Input
                  type="password"
                  value={row.value}
                  onChange={(e) =>
                    setSecretRows((prev) =>
                      prev.map((r, idx) => (idx === i ? { ...r, value: e.target.value } : r))
                    )
                  }
                  placeholder="Test value"
                  className="text-xs"
                />
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  onClick={() => setSecretRows((prev) => prev.filter((_, idx) => idx !== i))}
                >
                  <Trash2 className="h-3.5 w-3.5 text-status-down" />
                </Button>
              </div>
            ))}
          </div>

          <label className="flex items-start gap-2.5 rounded-lg border border-border p-3 text-xs text-muted">
            <Checkbox
              checked={confirmedTestEnv}
              onCheckedChange={(checked) => setConfirmedTestEnv(Boolean(checked))}
            />
            <span>
              I confirm this URL is authorized for automated testing and does not execute real
              payments, real-world submissions, or destructive actions.
            </span>
          </label>

          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={submitting}>
              {submitting ? "Saving..." : existingFlow ? "Save changes" : "Create flow"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
