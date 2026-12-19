"use client";

import { ListSkeleton } from "@/components/feedback/loading-skeletons";
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { ErrorState } from "@/components/feedback/error-state";
import { useActiveOrg } from "@/hooks/use-active-org";
import { useCurrentUser } from "@/hooks/use-current-user";
import { ApiError } from "@/lib/api/errors";
import {
  inviteMember,
  orgInvitationsQueryOptions,
  orgKeys,
  orgMembersQueryOptions,
  removeMember,
  revokeInvitation,
  updateMemberRole,
  type MembershipRole,
} from "@/lib/api/queries/organizations";
import { formatRelativeTime } from "@/lib/format/time";
import { can } from "@/lib/permissions";

export default function OrgMembersPage() {
  const queryClient = useQueryClient();
  const { user } = useCurrentUser();
  const { org } = useActiveOrg();
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState<MembershipRole>("member");
  const [inviting, setInviting] = useState(false);

  const orgId = org?.id ?? "";
  const isAdmin = can(org?.role, "manage_members");

  const membersQuery = useQuery({
    ...orgMembersQueryOptions(orgId),
    enabled: Boolean(orgId),
  });

  const invitationsQuery = useQuery({
    ...orgInvitationsQueryOptions(orgId),
    enabled: Boolean(orgId) && isAdmin,
  });

  if (!org) return null;

  async function handleInvite(e: React.FormEvent) {
    e.preventDefault();
    setInviting(true);
    try {
      await inviteMember(orgId, inviteEmail, inviteRole);
      setInviteEmail("");
      await queryClient.invalidateQueries({ queryKey: orgKeys.invitations(orgId) });
      toast.success("Invitation sent");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to send invitation.");
    } finally {
      setInviting(false);
    }
  }

  async function handleRoleChange(membershipId: string, role: MembershipRole) {
    try {
      await updateMemberRole(orgId, membershipId, role);
      await queryClient.invalidateQueries({ queryKey: orgKeys.members(orgId) });
      toast.success("Role updated");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to update role.");
    }
  }

  async function handleRemove(membershipId: string) {
    try {
      await removeMember(orgId, membershipId);
      await queryClient.invalidateQueries({ queryKey: orgKeys.members(orgId) });
      toast.success("Member removed");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to remove member.");
    }
  }

  async function handleRevokeInvite(invitationId: string) {
    try {
      await revokeInvitation(invitationId);
      await queryClient.invalidateQueries({ queryKey: orgKeys.invitations(orgId) });
      toast.success("Invitation revoked");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to revoke invitation.");
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold text-text">Members</h1>
        <p className="text-sm text-muted">Manage workspace roles and pending invitations.</p>
      </div>

      {isAdmin && (
        <Card>
          <CardHeader>
            <CardTitle>Invite member</CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={(e) => void handleInvite(e)} className="flex flex-wrap items-end gap-3">
              <div className="min-w-[240px] flex-1 space-y-1.5">
                <Label htmlFor="invite-email">Email</Label>
                <Input
                  id="invite-email"
                  type="email"
                  required
                  value={inviteEmail}
                  onChange={(e) => setInviteEmail(e.target.value)}
                  placeholder="teammate@example.com"
                />
              </div>
              <div className="w-40 space-y-1.5">
                <Label htmlFor="invite-role">Role</Label>
                <select
                  id="invite-role"
                  value={inviteRole}
                  onChange={(e) => setInviteRole(e.target.value as MembershipRole)}
                  className="h-9 w-full rounded-lg border border-border-strong bg-surface px-3 text-sm"
                >
                  <option value="admin">Admin</option>
                  <option value="member">Member</option>
                  <option value="viewer">Viewer</option>
                </select>
              </div>
              <Button type="submit" disabled={inviting}>
                {inviting && <Spinner />}
                {inviting ? "Sending…" : "Send invite"}
              </Button>
            </form>
          </CardContent>
        </Card>
      )}

      <Card>
        <CardHeader>
          <CardTitle>Workspace members</CardTitle>
        </CardHeader>
        <CardContent>
          {membersQuery.isLoading ? (
            <ListSkeleton rows={3} />
          ) : membersQuery.error ? (
            <ErrorState error={membersQuery.error} onRetry={() => void membersQuery.refetch()} />
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Name</TableHead>
                  <TableHead>Email</TableHead>
                  <TableHead>Role</TableHead>
                  <TableHead className="text-right">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {(membersQuery.data ?? []).map((member) => {
                  const isSelf = member.user.id === user?.id;
                  const canModify =
                    isAdmin &&
                    (org.role === "owner" || member.role !== "owner");
                  return (
                    <TableRow key={member.id}>
                      <TableCell className="font-medium">
                        {member.user.full_name} {isSelf && <Badge variant="secondary">You</Badge>}
                      </TableCell>
                      <TableCell className="text-muted">{member.user.email}</TableCell>
                      <TableCell>
                        {canModify && member.role !== "owner" ? (
                          <select
                            aria-label={`Role for ${member.user.email}`}
                            value={member.role}
                            onChange={(e) =>
                              void handleRoleChange(member.id, e.target.value as MembershipRole)
                            }
                            className="h-8 rounded-md border border-border-strong bg-surface px-2 text-xs"
                          >
                            <option value="admin">admin</option>
                            <option value="member">member</option>
                            <option value="viewer">viewer</option>
                          </select>
                        ) : (
                          <Badge>{member.role}</Badge>
                        )}
                      </TableCell>
                      <TableCell className="text-right">
                        {(canModify || isSelf) && member.role !== "owner" && (
                          <Button
                            type="button"
                            variant="ghost"
                            size="sm"
                            onClick={() => void handleRemove(member.id)}
                          >
                            {isSelf ? "Leave" : "Remove"}
                          </Button>
                        )}
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      {isAdmin && (invitationsQuery.data?.length ?? 0) > 0 && (
        <Card>
          <CardHeader>
            <CardTitle>Pending invitations</CardTitle>
          </CardHeader>
          <CardContent>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Email</TableHead>
                  <TableHead>Role</TableHead>
                  <TableHead>Expires</TableHead>
                  <TableHead className="text-right">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {(invitationsQuery.data ?? []).map((inv) => (
                  <TableRow key={inv.id}>
                    <TableCell>{inv.email}</TableCell>
                    <TableCell>
                      <Badge variant="secondary">{inv.role}</Badge>
                    </TableCell>
                    <TableCell className="text-muted">{formatRelativeTime(inv.expires_at)}</TableCell>
                    <TableCell className="text-right">
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        onClick={() => void handleRevokeInvite(inv.id)}
                      >
                        Revoke
                      </Button>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
