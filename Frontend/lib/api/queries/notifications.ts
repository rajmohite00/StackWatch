import { queryOptions } from "@tanstack/react-query";
import { apiFetch } from "@/lib/api/client";
import type { components } from "@/lib/api/schema";

export type ChannelRead = components["schemas"]["ChannelRead"];
export type ChannelCreateInput = components["schemas"]["ChannelCreate"];
export type ChannelUpdateInput = components["schemas"]["ChannelUpdate"];
export type ChannelType = components["schemas"]["ChannelType"];
export type DeliveryRead = components["schemas"]["DeliveryRead"];
export type DeliveryStatus = components["schemas"]["DeliveryStatus"];
export type ConfirmRecipientResponse = components["schemas"]["ConfirmRecipientResponse"];
export type TestNotificationResponse = components["schemas"]["TestNotificationResponse"];

export const notificationKeys = {
  channels: (orgId: string) => ["org", orgId, "notification-channels"] as const,
  deliveries: (orgId: string, filterKey: string) =>
    ["org", orgId, "notification-deliveries", filterKey] as const,
};

export const notificationChannelsQueryOptions = (orgId: string) =>
  queryOptions({
    queryKey: notificationKeys.channels(orgId),
    queryFn: () =>
      apiFetch<{ data: ChannelRead[] }>(`/organizations/${orgId}/notification-channels`).then(
        (r) => r.data
      ),
  });

export const notificationDeliveriesQueryOptions = (
  orgId: string,
  params: { channelId?: string; status?: DeliveryStatus | ""; cursor?: string | null } = {}
) => {
  const qs = new URLSearchParams();
  if (params.channelId) qs.set("channel_id", params.channelId);
  if (params.status) qs.set("status", params.status);
  if (params.cursor) qs.set("cursor", params.cursor);
  const queryStr = qs.toString();
  return queryOptions({
    queryKey: notificationKeys.deliveries(orgId, queryStr),
    queryFn: () =>
      apiFetch<{ data: DeliveryRead[]; next_cursor: string | null }>(
        `/organizations/${orgId}/notification-deliveries${queryStr ? `?${queryStr}` : ""}`
      ),
  });
};

export async function createNotificationChannel(
  orgId: string,
  input: ChannelCreateInput
): Promise<ChannelRead> {
  const res = await apiFetch<{ data: ChannelRead }>(
    `/organizations/${orgId}/notification-channels`,
    {
      method: "POST",
      body: input,
    }
  );
  return res.data;
}

export async function updateNotificationChannel(
  channelId: string,
  input: ChannelUpdateInput
): Promise<ChannelRead> {
  const res = await apiFetch<{ data: ChannelRead }>(`/notification-channels/${channelId}`, {
    method: "PATCH",
    body: input,
  });
  return res.data;
}

export async function deleteNotificationChannel(channelId: string): Promise<void> {
  await apiFetch<void>(`/notification-channels/${channelId}`, {
    method: "DELETE",
  });
}

export async function testNotificationChannel(
  channelId: string
): Promise<TestNotificationResponse> {
  const res = await apiFetch<{ data: TestNotificationResponse }>(
    `/notification-channels/${channelId}/test`,
    { method: "POST" }
  );
  return res.data;
}

export async function confirmNotificationRecipient(
  token: string
): Promise<ConfirmRecipientResponse> {
  const res = await apiFetch<{ data: ConfirmRecipientResponse }>(
    "/notification-recipients/confirm",
    {
      method: "POST",
      body: { token },
    }
  );
  return res.data;
}
