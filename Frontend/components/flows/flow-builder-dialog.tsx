"use client";

import { useEffect, useState } from "react";
import {
  ArrowDown,
  ArrowUp,
  ChevronDown,
  ChevronUp,
  Eye,
  EyeOff,
  HelpCircle,
  Plus,
  ShieldCheck,
  Sparkles,
  Trash2,
} from "lucide-react";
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

const SECRET_KEY_VALID_RE = /^[A-Z][A-Z0-9_]{1,47}$/;

const STEP_HINTS: Record<FlowStepType, string> = {
  navigate: "Enter a path like /login or a full URL.",
  click: 'Use visible button text (e.g. Sign In) or a CSS selector (e.g. button[type="submit"]).',
  enter_text: 'Enter the input selector (e.g. input[type="email"]) and value or click a secret chip below.',
  select_option: "Choose a dropdown element selector and the option value to select.",
  wait_for_element: 'Wait after login/click! Plain text like "My Orders" automatically matches visible text.',
  verify_element_exists: "Checks that a button, heading, or element is visible on the page.",
  verify_text: "Checks that a word/phrase appears on the page (e.g. Logout, My Orders, Dashboard).",
  verify_url: "Checks the browser URL contains the expected path (e.g. /dashboard).",
  verify_page_loaded: "Confirms the page finishes loading with no HTTP error. Title is optional.",
};

export type FlowDraft = {
  name: string;
  description?: string;
  base_url?: string;
  start_path?: string;
  steps: FlowStepInput[];
  secretKeys?: string[];
};

const FLOW_TEMPLATES: { id: string; label: string; description: string; draft: FlowDraft }[] = [
  {
    id: "login",
    label: "Login Flow",
    description: "Opens /login, fills test email & password, submits, and waits for logged-in page.",
    draft: {
      name: "Login Flow",
      description: "Checks that a test user can sign in and reach the logged-in screen.",
      start_path: "/login",
      secretKeys: ["TEST_EMAIL", "TEST_PASSWORD"],
      steps: [
        {
          name: "Open login page",
          step_type: "navigate",
          selector: "",
          value: "/login",
          expected_value: "",
          timeout_ms: 10000,
          config: {},
        },
        {
          name: "Enter email",
          step_type: "enter_text",
          selector: 'input[type="email"]',
          value: "{{secret.TEST_EMAIL}}",
          expected_value: "",
          timeout_ms: 10000,
          config: {},
        },
        {
          name: "Enter password",
          step_type: "enter_text",
          selector: 'input[type="password"]',
          value: "{{secret.TEST_PASSWORD}}",
          expected_value: "",
          timeout_ms: 10000,
          config: {},
        },
        {
          name: "Click login button",
          step_type: "click",
          selector: 'button[type="submit"]',
          value: "",
          expected_value: "",
          timeout_ms: 10000,
          config: {},
        },
        {
          name: "Wait for logged-in text",
          step_type: "wait_for_element",
          selector: "My Orders",
          value: "",
          expected_value: "",
          timeout_ms: 10000,
          config: {},
        },
        {
          name: "Verify logged in",
          step_type: "verify_text",
          selector: "",
          value: "",
          expected_value: "My Orders",
          timeout_ms: 10000,
          config: {},
        },
      ],
    },
  },
  {
    id: "signup",
    label: "Signup Check",
    description: "Uses an existing test email and verifies 'already exists' — zero fake users.",
    draft: {
      name: "Signup Flow (Safe Check)",
      description:
        "Submits an already-registered test email to verify the signup API & DB without creating junk accounts.",
      start_path: "/signup",
      secretKeys: ["TEST_EMAIL", "TEST_PASSWORD"],
      steps: [
        {
          name: "Open signup page",
          step_type: "navigate",
          selector: "",
          value: "/signup",
          expected_value: "",
          timeout_ms: 10000,
          config: {},
        },
        {
          name: "Enter existing test email",
          step_type: "enter_text",
          selector: 'input[type="email"]',
          value: "{{secret.TEST_EMAIL}}",
          expected_value: "",
          timeout_ms: 10000,
          config: {},
        },
        {
          name: "Enter password",
          step_type: "enter_text",
          selector: 'input[type="password"]',
          value: "{{secret.TEST_PASSWORD}}",
          expected_value: "",
          timeout_ms: 10000,
          config: {},
        },
        {
          name: "Submit signup form",
          step_type: "click",
          selector: 'button[type="submit"]',
          value: "",
          expected_value: "",
          timeout_ms: 10000,
          config: {},
        },
        {
          name: "Verify already exists message",
          step_type: "verify_text",
          selector: "",
          value: "",
          expected_value: "already",
          timeout_ms: 10000,
          config: {},
        },
      ],
    },
  },
  {
    id: "homepage",
    label: "Homepage Check",
    description: "Fast 2-step check that your main page loads properly.",
    draft: {
      name: "Homepage Load Check",
      description: "Verifies the homepage renders cleanly without errors.",
      start_path: "/",
      steps: [
        {
          name: "Open homepage",
          step_type: "navigate",
          selector: "",
          value: "/",
          expected_value: "",
          timeout_ms: 10000,
          config: {},
        },
        {
          name: "Verify page loaded",
          step_type: "verify_page_loaded",
          selector: "",
          value: "",
          expected_value: "",
          timeout_ms: 10000,
          config: {},
        },
      ],
    },
  },
  {
    id: "search",
    label: "Search Flow",
    description: "Verifies your site's search bar exists and responds.",
    draft: {
      name: "Search Flow",
      description: "Checks that the search bar is visible and interactive.",
      start_path: "/",
      steps: [
        {
          name: "Open homepage",
          step_type: "navigate",
          selector: "",
          value: "/",
          expected_value: "",
          timeout_ms: 10000,
          config: {},
        },
        {
          name: "Verify search box visible",
          step_type: "verify_element_exists",
          selector: 'input[type="search"], input[name*="search" i], input[placeholder*="search" i]',
          value: "",
          expected_value: "",
          timeout_ms: 10000,
          config: {},
        },
      ],
    },
  },
  {
    id: "contact",
    label: "Contact Page",
    description: "Checks the contact page loads without sending real spam emails.",
    draft: {
      name: "Contact Page Check",
      description: "Verifies /contact loads cleanly (does not auto-submit).",
      start_path: "/contact",
      steps: [
        {
          name: "Open contact page",
          step_type: "navigate",
          selector: "",
          value: "/contact",
          expected_value: "",
          timeout_ms: 10000,
          config: {},
        },
        {
          name: "Verify page loaded",
          step_type: "verify_page_loaded",
          selector: "",
          value: "",
          expected_value: "",
          timeout_ms: 10000,
          config: {},
        },
      ],
    },
  },
];

function cleanWebsiteUrl(raw: string): string {
  let url = raw.trim();
  url = url.replace(/^(https?:\/\/)+/i, (m) =>
    m.toLowerCase().startsWith("http://") ? "http://" : "https://"
  );
  if (url && !/^https?:\/\//i.test(url)) {
    url = `https://${url}`;
  }
  return url.replace(/\/+$/, "");
}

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
  initialDraft,
  defaultBaseUrl,
  onSaved,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  projectId: string;
  existingFlow?: UserFlowDetailRead | null;
  initialDraft?: FlowDraft | null;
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
  const [revealedSecrets, setRevealedSecrets] = useState<Record<number, boolean>>({});
  const [removedSecretKeys, setRemovedSecretKeys] = useState<string[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [guideOpen, setGuideOpen] = useState(false);

  const applyDraft = (draft: FlowDraft) => {
    setName(draft.name);
    setDescription(draft.description || "");
    if (draft.base_url) setBaseUrl(cleanWebsiteUrl(draft.base_url));
    if (draft.start_path) setStartPath(draft.start_path);
    setSteps(draft.steps.map((s) => ({ ...s, config: s.config || {} })));
    if (draft.secretKeys && draft.secretKeys.length > 0) {
      setSecretRows(draft.secretKeys.map((k) => ({ key: k, value: "" })));
      setRevealedSecrets({});
    }
    toast.success(`Loaded "${draft.name}" template — just fill in your URL & values!`);
  };

  useEffect(() => {
    if (!open) return;
    setGuideOpen(false);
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
      setRevealedSecrets({});
      setRemovedSecretKeys([]);
    } else if (initialDraft) {
      setName(initialDraft.name);
      setDescription(initialDraft.description || "");
      setBaseUrl(
        initialDraft.base_url ? cleanWebsiteUrl(initialDraft.base_url) : defaultBaseUrl || "https://"
      );
      setStartPath(initialDraft.start_path || "/");
      setScheduleEnabled(true);
      setIntervalSeconds(1800);
      setBlockHeavyAssets(true);
      setConfirmedTestEnv(true);
      setSteps(initialDraft.steps.map((s) => ({ ...s, config: s.config || {} })));
      setSecretRows((initialDraft.secretKeys || []).map((k) => ({ key: k, value: "" })));
      setRevealedSecrets({});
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
      setRevealedSecrets({});
      setRemovedSecretKeys([]);
    }
  }, [open, existingFlow, initialDraft, defaultBaseUrl]);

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

  const availableSecretKeys = Array.from(
    new Set([
      ...(existingFlow?.secret_keys.filter((k) => !removedSecretKeys.includes(k)) ?? []),
      ...secretRows
        .map((r) => r.key.trim().toUpperCase())
        .filter((k) => SECRET_KEY_VALID_RE.test(k)),
    ])
  );

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleanedUrl = cleanWebsiteUrl(baseUrl);
    if (!name.trim() || !cleanedUrl || cleanedUrl === "https://") {
      toast.error("Please enter a flow name and valid website URL.");
      return;
    }
    if (!confirmedTestEnv) {
      toast.error("Please confirm this flow runs on an authorized / test environment.");
      return;
    }

    for (const row of secretRows) {
      const k = row.key.trim().toUpperCase();
      if (k && !SECRET_KEY_VALID_RE.test(k)) {
        toast.error(
          `Invalid variable name "${row.key}". Use a label like TEST_EMAIL (not an email address).`
        );
        return;
      }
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
          base_url: cleanedUrl,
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
          base_url: cleanedUrl,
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
            Pick a 1-click template or define custom steps StackWatch should verify automatically.
          </DialogDescription>
        </DialogHeader>

        {/* 1-Click Ready Templates (new flows only) */}
        {!existingFlow && (
          <div className="space-y-2 rounded-lg border border-border bg-surface-raised p-3">
            <p className="flex items-center gap-1.5 text-xs font-medium text-text">
              <Sparkles className="h-3.5 w-3.5 text-accent" />
              Quick Start — 1-Click Templates
            </p>
            <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {FLOW_TEMPLATES.map((tpl) => (
                <button
                  key={tpl.id}
                  type="button"
                  onClick={() => applyDraft(tpl.draft)}
                  className="rounded-lg border border-border bg-surface p-2.5 text-left transition-colors hover:border-accent hover:bg-accent-soft/40"
                >
                  <p className="text-xs font-semibold text-text">{tpl.label}</p>
                  <p className="mt-0.5 text-[11px] leading-snug text-muted">{tpl.description}</p>
                </button>
              ))}
            </div>
          </div>
        )}

        {/* Collapsible 30-second Setup Guide */}
        <div className="rounded-lg border border-border bg-surface">
          <button
            type="button"
            onClick={() => setGuideOpen((v) => !v)}
            className="flex w-full items-center justify-between px-3 py-2 text-xs font-medium text-muted hover:text-text"
          >
            <span className="flex items-center gap-1.5">
              <HelpCircle className="h-3.5 w-3.5 text-accent" />
              New to flows? 30-second setup guide
            </span>
            {guideOpen ? (
              <ChevronUp className="h-3.5 w-3.5" />
            ) : (
              <ChevronDown className="h-3.5 w-3.5" />
            )}
          </button>
          {guideOpen && (
            <div className="space-y-1.5 border-t border-border px-3 py-2.5 text-xs text-muted">
              <p>
                <strong className="text-text">1. Website URL:</strong> Enter just your main domain
                (e.g. <code className="font-mono">https://myapp.com</code>). Double{" "}
                <code className="font-mono">https://</code> is auto-cleaned.
              </p>
              <p>
                <strong className="text-text">2. Selectors made easy:</strong> For a button or text,
                just type its visible label (e.g. <code className="font-mono">My Orders</code>). For
                inputs, use <code className="font-mono">input[type=&quot;email&quot;]</code> or right-click
                the field → <em>Inspect</em>.
              </p>
              <p>
                <strong className="text-text">3. Test credentials:</strong> Put a label like{" "}
                <code className="font-mono">TEST_EMAIL</code> in the left box and the real test email
                in the right box — then click the <code className="font-mono">Insert</code> chip on a
                step!
              </p>
            </div>
          )}
        </div>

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
                onBlur={() => {
                  if (baseUrl.trim() && baseUrl.trim() !== "https://") {
                    setBaseUrl(cleanWebsiteUrl(baseUrl));
                  }
                }}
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
                <div key={idx} className="space-y-2 rounded-lg border border-border bg-surface p-3">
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
                        onClick={() => setSteps((prev) => prev.filter((_, i) => i !== idx))}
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

                  <p className="text-[11px] text-subtle">{STEP_HINTS[step.step_type]}</p>

                  {(NEEDS_SELECTOR.has(step.step_type) || step.step_type === "verify_text") && (
                    <Input
                      value={step.selector || ""}
                      onChange={(e) => updateStep(idx, { selector: e.target.value })}
                      placeholder={
                        step.step_type === "verify_text"
                          ? "Optional selector (leave blank to search whole page)"
                          : step.step_type === "wait_for_element"
                            ? "Visible text (e.g. My Orders) or CSS selector"
                            : 'CSS selector (e.g. #email, button[type="submit"]) or visible text'
                      }
                      className="font-mono text-xs"
                    />
                  )}

                  {NEEDS_VALUE.has(step.step_type) && (
                    <div className="space-y-1.5">
                      <Input
                        value={step.value || ""}
                        onChange={(e) => updateStep(idx, { value: e.target.value })}
                        placeholder={
                          step.step_type === "navigate"
                            ? "Path or URL (e.g. /login)"
                            : "Value or click a secret chip below"
                        }
                        className="font-mono text-xs"
                      />
                      {step.step_type !== "navigate" && availableSecretKeys.length > 0 && (
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="text-[11px] text-subtle">Insert secret:</span>
                          {availableSecretKeys.map((k) => (
                            <button
                              key={k}
                              type="button"
                              onClick={() => updateStep(idx, { value: `{{secret.${k}}}` })}
                              className="rounded border border-accent/30 bg-accent-soft px-1.5 py-0.5 font-mono text-[11px] text-accent transition-colors hover:bg-accent hover:text-white"
                            >
                              {`{{secret.${k}}}`}
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  )}

                  {NEEDS_EXPECTED.has(step.step_type) && (
                    <Input
                      value={step.expected_value || ""}
                      onChange={(e) => updateStep(idx, { expected_value: e.target.value })}
                      placeholder={
                        step.step_type === "verify_url"
                          ? "Expected URL part (e.g. /dashboard)"
                          : step.step_type === "verify_page_loaded"
                            ? "Optional expected page title"
                            : "Expected text on page (e.g. My Orders)"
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
                  Put a label (like <code className="font-mono">TEST_EMAIL</code>) on the{" "}
                  <strong>left</strong> and the actual test value on the <strong>right</strong>.
                  Values are encrypted and never shown again.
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

            {secretRows.map((row, i) => {
              const trimmedKey = row.key.trim().toUpperCase();
              const hasBadKey = trimmedKey.length > 0 && !SECRET_KEY_VALID_RE.test(trimmedKey);
              return (
                <div key={i} className="space-y-1">
                  <div className="grid gap-2 sm:grid-cols-[1fr_1fr_auto]">
                    <Input
                      value={row.key}
                      onChange={(e) =>
                        setSecretRows((prev) =>
                          prev.map((r, idx) =>
                            idx === i ? { ...r, key: e.target.value.toUpperCase() } : r
                          )
                        )
                      }
                      placeholder="Label (e.g. TEST_EMAIL)"
                      className="font-mono text-xs"
                    />
                    <div className="relative">
                      <Input
                        type={revealedSecrets[i] ? "text" : "password"}
                        value={row.value}
                        onChange={(e) =>
                          setSecretRows((prev) =>
                            prev.map((r, idx) => (idx === i ? { ...r, value: e.target.value } : r))
                          )
                        }
                        placeholder="Actual test email or password"
                        className="pr-9 text-xs"
                      />
                      <button
                        type="button"
                        onClick={() =>
                          setRevealedSecrets((prev) => ({ ...prev, [i]: !prev[i] }))
                        }
                        aria-label={revealedSecrets[i] ? "Hide value" : "Show value"}
                        title={revealedSecrets[i] ? "Hide value" : "Show value"}
                        className="absolute inset-y-0 right-0 flex w-9 items-center justify-center text-muted hover:text-text"
                      >
                        {revealedSecrets[i] ? (
                          <EyeOff className="h-3.5 w-3.5" />
                        ) : (
                          <Eye className="h-3.5 w-3.5" />
                        )}
                      </button>
                    </div>
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      onClick={() => setSecretRows((prev) => prev.filter((_, idx) => idx !== i))}
                    >
                      <Trash2 className="h-3.5 w-3.5 text-status-down" />
                    </Button>
                  </div>
                  {hasBadKey && (
                    <p className="text-[11px] text-status-down">
                      Use a simple name like <code>TEST_EMAIL</code> (letters, digits, underscore
                      only) in the left box — put the real email/password in the right box.
                    </p>
                  )}
                </div>
              );
            })}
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
