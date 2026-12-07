"use client";

import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, Pencil, Plus, Send, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { ConfirmDialog } from "@/components/feedback/confirm-dialog";
import { DataTable } from "@/components/feedback/data-table";
import { EmptyState } from "@/components/feedback/empty-state";
import { ErrorState } from "@/components/feedback/error-state";
import { RelativeTime } from "@/components/feedback/relative-time";
import { ChannelForm } from "@/components/forms/channel-form";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Switch } from "@/components/ui/switch";
import { useActiveOrg } from "@/hooks/use-active-org";
import { ApiError } from "@/lib/api/errors";
import {
  createNotificationChannel,
  deleteNotificationChannel,
  notificationChannelsQueryOptions,
  notificationDeliveriesQueryOptions,
  notificationKeys,
  testNotificationChannel,
  updateNotificationChannel,
  type ChannelCreateInput,
  type ChannelRead,
  type ChannelUpdateInput,
  type DeliveryStatus,
} from "@/lib/api/queries/notifications";
import { projectsListQueryOptions } from "@/lib/api/queries/projects";
import { can } from "@/lib/permissions";

const DELIVERY_STATUS_VARIANT: Record<
  DeliveryStatus,
  "success" | "destructive" | "warning" | "secondary"
> = {
  sent: "success",
  failed: "destructive",
  throttled: "warning",
  queued: "secondary",
};

export default function NotificationSettingsPage() {
  const queryClient = useQueryClient();
  const { org } = useActiveOrg();
  const orgId = org?.id ?? "";

  const [createOpen, setCreateOpen] = useState(false);
  const [editing, setEditing] = useState<ChannelRead | null>(null);
  const [deletingTarget, setDeletingTarget] = useState<ChannelRead | null>(null);
  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [testingId, setTestingId] = useState<string | null>(null);
  const [deliveryCursor, setDeliveryCursor] = useState<string | null>(null);

  const channelsQuery = useQuery({
    ...notificationChannelsQueryOptions(orgId),
    enabled: Boolean(orgId),
  });
  const deliveriesQuery = useQuery({
    ...notificationDeliveriesQueryOptions(orgId, { cursor: deliveryCursor }),
    enabled: Boolean(orgId),
  });
  const projectsQuery = useQuery({
    ...projectsListQueryOptions(orgId),
    enabled: Boolean(orgId),
  });

  if (!org) return null;

  const canManage = can(org.role, "manage_notifications");
  const channels = channelsQuery.data ?? [];
  const projects = projectsQuery.data ?? [];
  const channelNameMap = new Map(channels.map((ch) => [ch.id, ch.name]));

  async function refreshAll() {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: notificationKeys.channels(orgId) }),
      queryClient.invalidateQueries({ queryKey: ["org", orgId, "notification-deliveries"] }),
    ]);
  }

  async function handleCreate(payload: ChannelCreateInput | ChannelUpdateInput) {
    setSaving(true);
    try {
      await createNotificationChannel(orgId, payload as ChannelCreateInput);
      await refreshAll();
      toast.success("Notification channel created.");
      setCreateOpen(false);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to create channel.");
    } finally {
      setSaving(false);
    }
  }

  async function handleUpdate(payload: ChannelCreateInput | ChannelUpdateInput) {
    if (!editing) return;
    setSaving(true);
    try {
      await updateNotificationChannel(editing.id, payload as ChannelUpdateInput);
      await refreshAll();
      toast.success("Notification channel updated.");
      setEditing(null);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to update channel.");
    } finally {
      setSaving(false);
    }
  }

  async function handleToggleEnabled(ch: ChannelRead) {
    try {
      await updateNotificationChannel(ch.id, { enabled: !ch.enabled });
      await refreshAll();
      toast.success(ch.enabled ? "Channel paused." : "Channel enabled.");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to update channel.");
    }
  }

  async function handleTest(ch: ChannelRead) {
    setTestingId(ch.id);
    try {
      await testNotificationChannel(ch.id);
      await refreshAll();
      toast.success(`Test notification queued for ${ch.name}.`);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to send test notification.");
    } finally {
      setTestingId(null);
    }
  }

  async function handleDelete() {
    if (!deletingTarget) return;
    setDeleting(true);
    try {
      await deleteNotificationChannel(deletingTarget.id);
      await refreshAll();
      toast.success("Notification channel deleted.");
      setDeletingTarget(null);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to delete channel.");
    } finally {
      setDeleting(false);
    }
  }

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader className="flex flex-row items-center justify-between gap-4 space-y-0">
          <div>
            <CardTitle>Notification channels</CardTitle>
            <CardDescription>
              Configure email, Discord, Slack, and signed webhook alert destinations.
            </CardDescription>
          </div>
          {canManage && (
            <Button type="button" size="sm" onClick={() => setCreateOpen(true)}>
              <Plus className="h-4 w-4" />
              <span>Add channel</span>
            </Button>
          )}
        </CardHeader>
        <CardContent>
          {channelsQuery.error ? (
            <ErrorState
              error={channelsQuery.error}
              onRetry={() => void channelsQuery.refetch()}
            />
          ) : (
            <DataTable
              loading={channelsQuery.isLoading}
              rows={channels}
              rowKey={(ch) => ch.id}
              columns={[
                {
                  key: "name",
                  header: "Channel",
                  render: (ch) => (
                    <div className="space-y-0.5">
                      <div className="flex items-center gap-2">
                        <span className="font-medium text-text">{ch.name}</span>
                        <Badge variant="secondary" className="uppercase">
                          {ch.type}
                        </Badge>
                      </div>
                      <p className="font-mono text-xs text-muted">{ch.config_preview}</p>
                    </div>
                  ),
                },
                {
                  key: "events",
                  header: "Events",
                  render: (ch) => (
                    <div className="flex flex-wrap gap-1">
                      {ch.events.map((ev) => (
                        <Badge key={ev} variant="default" className="text-[11px]">
                          {ev}
                        </Badge>
                      ))}
                    </div>
                  ),
                },
                {
                  key: "scope",
                  header: "Scope",
                  render: (ch) => (
                    <span className="text-xs text-muted">
                      {ch.project_ids && ch.project_ids.length > 0
                        ? `${ch.project_ids.length} project(s)`
                        : "All projects"}
                    </span>
                  ),
                },
                {
                  key: "enabled",
                  header: "Enabled",
                  render: (ch) => (
                    <Switch
                      checked={ch.enabled}
                      disabled={!canManage}
                      onCheckedChange={() => void handleToggleEnabled(ch)}
                      aria-label={`Toggle ${ch.name}`}
                    />
                  ),
                },
                {
                  key: "actions",
                  header: "",
                  render: (ch) =>
                    canManage ? (
                      <div className="flex justify-end gap-1">
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          disabled={testingId === ch.id}
                          onClick={() => void handleTest(ch)}
                        >
                          <Send className="h-3.5 w-3.5" />
                          <span>{testingId === ch.id ? "Sending…" : "Test"}</span>
                        </Button>
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          aria-label={`Edit ${ch.name}`}
                          onClick={() => setEditing(ch)}
                        >
                          <Pencil className="h-3.5 w-3.5" />
                        </Button>
                        <Button
                          type="button"
                          variant="ghost"
                          size="sm"
                          aria-label={`Delete ${ch.name}`}
                          onClick={() => setDeletingTarget(ch)}
                        >
                          <Trash2 className="h-3.5 w-3.5 text-status-down" />
                        </Button>
                      </div>
                    ) : null,
                },
              ]}
              empty={
                <EmptyState
                  icon={Bell}
                  title="No notification channels"
                  description="Until you add a channel, critical alerts automatically go to verified workspace owner emails. Add a channel to customize recipients, Discord, Slack, or webhooks."
                  action={
                    canManage ? (
                      <Button type="button" size="sm" onClick={() => setCreateOpen(true)}>
                        Add channel
                      </Button>
                    ) : undefined
                  }
                />
              }
            />
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Recent deliveries</CardTitle>
          <CardDescription>
            Delivery status and throttle history for notifications sent by this workspace.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {deliveriesQuery.error ? (
            <ErrorState
              error={deliveriesQuery.error}
              onRetry={() => void deliveriesQuery.refetch()}
            />
          ) : (
            <DataTable
              loading={deliveriesQuery.isLoading}
              rows={deliveriesQuery.data?.data ?? []}
              rowKey={(d) => d.id}
              columns={[
                {
                  key: "status",
                  header: "Status",
                  render: (d) => (
                    <Badge variant={DELIVERY_STATUS_VARIANT[d.status] ?? "secondary"}>
                      {d.status}
                    </Badge>
                  ),
                },
                {
                  key: "event",
                  header: "Event",
                  render: (d) => <span className="font-mono text-xs text-text">{d.event_type}</span>,
                },
                {
                  key: "channel",
                  header: "Channel",
                  render: (d) => (
                    <span className="text-sm text-text">
                      {channelNameMap.get(d.channel_id) ?? d.channel_id}
                    </span>
                  ),
                },
                {
                  key: "attempts",
                  header: "Attempts",
                  render: (d) => <span className="font-mono text-xs">{d.attempts}</span>,
                },
                {
                  key: "error",
                  header: "Error / Note",
                  render: (d) => (
                    <span className="text-xs text-muted">{d.last_error ?? "—"}</span>
                  ),
                },
                {
                  key: "time",
                  header: "Created",
                  render: (d) => (
                    <span className="text-xs text-muted">
                      <RelativeTime value={d.created_at} />
                    </span>
                  ),
                },
              ]}
              empty={
                <EmptyState
                  title="No deliveries yet"
                  description="Notifications appear here once triggered or tested."
                />
              }
            />
          )}

          {deliveriesQuery.data?.next_cursor && (
            <div className="flex justify-end">
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setDeliveryCursor(deliveriesQuery.data?.next_cursor ?? null)}
              >
                Load older deliveries
              </Button>
            </div>
          )}
        </CardContent>
      </Card>

      <Dialog open={createOpen} onOpenChange={setCreateOpen}>
        <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>Add notification channel</DialogTitle>
            <DialogDescription>
              Encrypted at rest. Webhook tokens and emails are masked in listings.
            </DialogDescription>
          </DialogHeader>
          <ChannelForm
            mode="create"
            projects={projects}
            submitting={saving}
            onCancel={() => setCreateOpen(false)}
            onSubmit={handleCreate}
          />
        </DialogContent>
      </Dialog>

      <Dialog open={Boolean(editing)} onOpenChange={(open) => !open && setEditing(null)}>
        <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>Edit notification channel</DialogTitle>
            <DialogDescription>
              Update subscriptions, project scope, or destination credentials.
            </DialogDescription>
          </DialogHeader>
          {editing && (
            <ChannelForm
              mode="edit"
              initial={editing}
              projects={projects}
              submitting={saving}
              onCancel={() => setEditing(null)}
              onSubmit={handleUpdate}
            />
          )}
        </DialogContent>
      </Dialog>

      <ConfirmDialog
        open={Boolean(deletingTarget)}
        onOpenChange={(open) => !open && setDeletingTarget(null)}
        title="Delete notification channel"
        description={`Stop sending notifications to "${deletingTarget?.name ?? ""}"?`}
        confirmLabel="Delete channel"
        destructive
        loading={deleting}
        onConfirm={handleDelete}
      />
    </div>
  );
}
