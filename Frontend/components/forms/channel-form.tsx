"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import type {
  ChannelCreateInput,
  ChannelRead,
  ChannelType,
  ChannelUpdateInput,
} from "@/lib/api/queries/notifications";
import type { ProjectRead } from "@/lib/api/queries/projects";

const EVENT_OPTIONS: { value: string; label: string; description: string }[] = [
  {
    value: "incident.opened",
    label: "Incident opened",
    description: "Alert immediately when a monitor goes down or SSL becomes invalid.",
  },
  {
    value: "incident.resolved",
    label: "Incident resolved",
    description: "Alert when a monitor recovers or an incident is resolved.",
  },
  {
    value: "ssl.expiring",
    label: "SSL expiring",
    description: "Warn at 30, 14, 7, 3, and 1 days before certificate expiration.",
  },
  {
    value: "deployment.failed",
    label: "Deployment failed",
    description: "Alert when a tracked GitHub deployment fails.",
  },
  {
    value: "analysis.completed",
    label: "AI analysis completed",
    description: "Notify when an incident root cause analysis finishes.",
  },
  {
    value: "pull_request.created",
    label: "Draft PR created",
    description: "Notify when a StackWatch-approved draft pull request is opened.",
  },
];

const DISCORD_WEBHOOK_REGEX =
  /^https:\/\/(discord\.com|discordapp\.com)\/api\/webhooks\/\d+\/[\w-]+$/;
const SLACK_WEBHOOK_REGEX =
  /^https:\/\/hooks\.slack\.com\/services\/[A-Za-z0-9]+\/[A-Za-z0-9]+\/[A-Za-z0-9]+$/;

const CHANNEL_TYPE_LABELS: Record<ChannelType, string> = {
  email: "Email",
  discord: "Discord",
  slack: "Slack",
  webhook: "Webhook",
};

export type ChannelFormProps = {
  mode: "create" | "edit";
  initial?: ChannelRead | null;
  projects: ProjectRead[];
  submitting?: boolean;
  onCancel: () => void;
  onSubmit: (payload: ChannelCreateInput | ChannelUpdateInput) => Promise<void>;
};

export function ChannelForm({
  mode,
  initial,
  projects,
  submitting = false,
  onCancel,
  onSubmit,
}: ChannelFormProps) {
  const [type, setType] = useState<ChannelType>(initial?.type ?? "email");
  const [name, setName] = useState(initial?.name ?? "");
  const [recipientsText, setRecipientsText] = useState("");
  const [webhookUrl, setWebhookUrl] = useState("");
  const [signingSecret, setSigningSecret] = useState("");
  const [events, setEvents] = useState<string[]>(
    initial?.events ?? ["incident.opened", "incident.resolved", "ssl.expiring"]
  );
  const [allProjects, setAllProjects] = useState<boolean>(
    !initial?.project_ids || initial.project_ids.length === 0
  );
  const [selectedProjectIds, setSelectedProjectIds] = useState<string[]>(
    initial?.project_ids ?? []
  );
  const [enabled, setEnabled] = useState<boolean>(initial?.enabled ?? true);
  const [formError, setFormError] = useState<string | null>(null);

  function toggleEvent(ev: string) {
    setEvents((prev) => (prev.includes(ev) ? prev.filter((item) => item !== ev) : [...prev, ev]));
  }

  function toggleProject(pid: string) {
    setSelectedProjectIds((prev) =>
      prev.includes(pid) ? prev.filter((id) => id !== pid) : [...prev, pid]
    );
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setFormError(null);

    if (!name.trim()) {
      setFormError("Channel name is required.");
      return;
    }
    if (events.length === 0) {
      setFormError("Select at least one alert event.");
      return;
    }

    const projectIdsPayload = allProjects
      ? null
      : selectedProjectIds.length > 0
        ? selectedProjectIds
        : null;

    if (mode === "create") {
      if (type === "email") {
        const recipients = recipientsText
          .split(/[\n,]+/)
          .map((s) => s.trim())
          .filter(Boolean);
        if (recipients.length === 0 || recipients.length > 10) {
          setFormError("Enter between 1 and 10 email recipients (comma or line separated).");
          return;
        }
        await onSubmit({
          type: "email",
          name: name.trim(),
          events,
          project_ids: projectIdsPayload,
          enabled,
          recipients,
        });
        return;
      }

      if (type === "discord") {
        if (!DISCORD_WEBHOOK_REGEX.test(webhookUrl.trim())) {
          setFormError(
            "Discord webhook URL must match https://discord.com/api/webhooks/<id>/<token>."
          );
          return;
        }
        await onSubmit({
          type: "discord",
          name: name.trim(),
          events,
          project_ids: projectIdsPayload,
          enabled,
          webhook_url: webhookUrl.trim(),
        });
        return;
      }

      if (type === "slack") {
        if (!SLACK_WEBHOOK_REGEX.test(webhookUrl.trim())) {
          setFormError(
            "Slack webhook URL must match https://hooks.slack.com/services/<T>/<B>/<token>."
          );
          return;
        }
        await onSubmit({
          type: "slack",
          name: name.trim(),
          events,
          project_ids: projectIdsPayload,
          enabled,
          webhook_url: webhookUrl.trim(),
        });
        return;
      }

      const trimmedUrl = webhookUrl.trim();
      if (!trimmedUrl.startsWith("https://")) {
        setFormError("Generic webhook URL must start with https://.");
        return;
      }
      const trimmedSecret = signingSecret.trim();
      if (trimmedSecret && trimmedSecret.length < 8) {
        setFormError("Signing secret must be at least 8 characters if provided.");
        return;
      }
      await onSubmit({
        type: "webhook",
        name: name.trim(),
        events,
        project_ids: projectIdsPayload,
        enabled,
        webhook_url: trimmedUrl,
        ...(trimmedSecret ? { signing_secret: trimmedSecret } : {}),
      });
      return;
    }

    // Edit mode
    const updatePayload: ChannelUpdateInput = {
      name: name.trim(),
      events,
      project_ids: projectIdsPayload,
      enabled,
    };

    if (type === "email" && recipientsText.trim()) {
      const recipients = recipientsText
        .split(/[\n,]+/)
        .map((s) => s.trim())
        .filter(Boolean);
      if (recipients.length === 0 || recipients.length > 10) {
        setFormError("Enter between 1 and 10 email recipients.");
        return;
      }
      updatePayload.recipients = recipients;
    }

    if (type === "discord" && webhookUrl.trim()) {
      if (!DISCORD_WEBHOOK_REGEX.test(webhookUrl.trim())) {
        setFormError(
          "Discord webhook URL must match https://discord.com/api/webhooks/<id>/<token>."
        );
        return;
      }
      updatePayload.webhook_url = webhookUrl.trim();
    }

    if (type === "slack" && webhookUrl.trim()) {
      if (!SLACK_WEBHOOK_REGEX.test(webhookUrl.trim())) {
        setFormError(
          "Slack webhook URL must match https://hooks.slack.com/services/<T>/<B>/<token>."
        );
        return;
      }
      updatePayload.webhook_url = webhookUrl.trim();
    }

    if (type === "webhook") {
      if (webhookUrl.trim()) {
        if (!webhookUrl.trim().startsWith("https://")) {
          setFormError("Generic webhook URL must start with https://.");
          return;
        }
        updatePayload.webhook_url = webhookUrl.trim();
      }
      if (signingSecret.trim()) {
        if (signingSecret.trim().length < 8) {
          setFormError("Signing secret must be at least 8 characters.");
          return;
        }
        updatePayload.signing_secret = signingSecret.trim();
      }
    }

    await onSubmit(updatePayload);
  }

  return (
    <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
      {mode === "create" && (
        <div className="space-y-1.5">
          <Label>Channel type</Label>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            {(["email", "discord", "slack", "webhook"] as const).map((option) => (
              <button
                key={option}
                type="button"
                onClick={() => setType(option)}
                className={`rounded-lg border px-3 py-2 text-left text-sm font-medium transition-colors ${
                  type === option
                    ? "border-primary bg-primary/10 text-text"
                    : "border-border bg-background text-muted hover:text-text"
                }`}
              >
                {CHANNEL_TYPE_LABELS[option]}
              </button>
            ))}
          </div>
        </div>
      )}

      <div className="space-y-1.5">
        <Label htmlFor="channel-name">Channel name</Label>
        <Input
          id="channel-name"
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder={
            type === "email"
              ? "On-Call Engineering"
              : type === "webhook"
                ? "PagerDuty / Custom Endpoint"
                : "#ops-alerts"
          }
          maxLength={80}
          required
        />
      </div>

      {type === "email" ? (
        <div className="space-y-1.5">
          <Label htmlFor="channel-recipients">
            {mode === "edit" ? "Replace recipients (leave blank to keep current)" : "Recipients (1–10 emails)"}
          </Label>
          <Textarea
            id="channel-recipients"
            value={recipientsText}
            onChange={(e) => setRecipientsText(e.target.value)}
            placeholder="oncall@company.com, lead@company.com"
            rows={3}
          />
          <p className="text-xs text-muted">
            {mode === "edit" && initial
              ? `Current: ${initial.config_preview}. `
              : ""}
            External recipients outside the organization must click a confirmation link before alerts are sent.
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          <div className="space-y-1.5">
            <Label htmlFor="channel-webhook">
              {mode === "edit"
                ? "Replace webhook URL (leave blank to keep current)"
                : `${CHANNEL_TYPE_LABELS[type]} webhook URL`}
            </Label>
            <Input
              id="channel-webhook"
              type="url"
              value={webhookUrl}
              onChange={(e) => setWebhookUrl(e.target.value)}
              placeholder={
                type === "slack"
                  ? "https://hooks.slack.com/services/T000/B000/xxxx"
                  : type === "webhook"
                    ? "https://api.example.com/webhooks/stackwatch"
                    : "https://discord.com/api/webhooks/1234567890/..."
              }
            />
            {mode === "edit" && initial && (
              <p className="font-mono text-xs text-muted">Current: {initial.config_preview}</p>
            )}
          </div>

          {type === "webhook" && (
            <div className="space-y-1.5">
              <Label htmlFor="channel-signing-secret">
                {mode === "edit"
                  ? "Replace signing secret (optional, min 8 chars)"
                  : "HMAC signing secret (optional, min 8 chars)"}
              </Label>
              <Input
                id="channel-signing-secret"
                type="password"
                value={signingSecret}
                onChange={(e) => setSigningSecret(e.target.value)}
                placeholder="Shared secret for X-StackWatch-Signature"
                maxLength={256}
              />
              <p className="text-xs text-muted">
                Signed requests include <code>X-StackWatch-Timestamp</code> and{" "}
                <code>X-StackWatch-Signature: v1=&lt;hmac-sha256&gt;</code>.
              </p>
            </div>
          )}
        </div>
      )}

      <div className="space-y-2">
        <Label>Events</Label>
        <div className="space-y-2 rounded-lg border border-border bg-background p-3">
          {EVENT_OPTIONS.map((opt) => (
            <label key={opt.value} className="flex cursor-pointer items-start gap-2.5">
              <Checkbox
                checked={events.includes(opt.value)}
                onCheckedChange={() => toggleEvent(opt.value)}
                className="mt-0.5"
              />
              <div className="space-y-0.5">
                <span className="block text-sm font-medium text-text">{opt.label}</span>
                <span className="block text-xs text-muted">{opt.description}</span>
              </div>
            </label>
          ))}
        </div>
      </div>

      {projects.length > 0 && (
        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <Label>Project scope</Label>
            <label className="flex items-center gap-2 text-xs text-muted">
              <Checkbox
                checked={allProjects}
                onCheckedChange={(checked) => setAllProjects(Boolean(checked))}
              />
              <span>All projects</span>
            </label>
          </div>
          {!allProjects && (
            <div className="grid max-h-36 grid-cols-1 gap-1.5 overflow-y-auto rounded-lg border border-border bg-background p-2.5 sm:grid-cols-2">
              {projects.map((p) => (
                <label key={p.id} className="flex cursor-pointer items-center gap-2 text-xs">
                  <Checkbox
                    checked={selectedProjectIds.includes(p.id)}
                    onCheckedChange={() => toggleProject(p.id)}
                  />
                  <span className="truncate text-text">{p.name}</span>
                </label>
              ))}
            </div>
          )}
        </div>
      )}

      <div className="flex items-center justify-between rounded-lg border border-border bg-background px-3 py-2">
        <div>
          <p className="text-sm font-medium text-text">Channel enabled</p>
          <p className="text-xs text-muted">Paused channels do not dispatch notifications.</p>
        </div>
        <Switch checked={enabled} onCheckedChange={setEnabled} />
      </div>

      {formError && <p className="text-sm text-status-down">{formError}</p>}

      <div className="flex justify-end gap-2 pt-2">
        <Button type="button" variant="outline" onClick={onCancel} disabled={submitting}>
          Cancel
        </Button>
        <Button type="submit" disabled={submitting}>
          {submitting
            ? "Saving…"
            : mode === "create"
              ? "Create channel"
              : "Save changes"}
        </Button>
      </div>
    </form>
  );
}
