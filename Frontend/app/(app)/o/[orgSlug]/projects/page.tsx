"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { FolderGit2, Plus } from "lucide-react";
import { DataTable } from "@/components/feedback/data-table";
import { EmptyState } from "@/components/feedback/empty-state";
import { ErrorState } from "@/components/feedback/error-state";
import { PageHeader } from "@/components/layout/page-header";
import { RelativeTime } from "@/components/feedback/relative-time";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { useActiveOrg } from "@/hooks/use-active-org";
import { projectsListQueryOptions } from "@/lib/api/queries/projects";
import { can } from "@/lib/permissions";

export default function ProjectsListPage() {
  const { org, orgSlug } = useActiveOrg();
  const orgId = org?.id ?? "";

  const projectsQuery = useQuery({
    ...projectsListQueryOptions(orgId),
    enabled: Boolean(orgId),
  });

  if (!org) return null;
  const canCreate = can(org.role, "manage_monitors");

  return (
    <div className="space-y-6">
      <PageHeader
        title="Projects"
        description="Applications monitored in this workspace."
        actions={
          canCreate ? (
            <Button asChild size="sm">
              <Link href={`/o/${orgSlug}/projects/new`}>
                <Plus className="h-4 w-4" />
                <span>Create project</span>
              </Link>
            </Button>
          ) : undefined
        }
      />

      {projectsQuery.error ? (
        <ErrorState error={projectsQuery.error} onRetry={() => void projectsQuery.refetch()} />
      ) : (
        <DataTable
          loading={projectsQuery.isLoading}
          rows={projectsQuery.data ?? []}
          rowKey={(row) => row.id}
          columns={[
            {
              key: "name",
              header: "Name",
              render: (row) => (
                <Link
                  href={`/o/${orgSlug}/projects/${row.id}`}
                  className="font-medium text-text hover:text-accent hover:underline"
                >
                  {row.name}
                </Link>
              ),
            },
            {
              key: "environment",
              header: "Environment",
              render: (row) => <Badge variant="secondary">{row.environment}</Badge>,
            },
            {
              key: "url",
              header: "Production URL",
              render: (row) => (
                <span className="font-mono text-xs text-muted">{row.production_url || "—"}</span>
              ),
            },
            {
              key: "created",
              header: "Created",
              render: (row) => (
                <span className="text-xs text-muted">
                  <RelativeTime value={row.created_at} />
                </span>
              ),
            },
          ]}
          empty={
            <EmptyState
              icon={FolderGit2}
              title="No projects yet"
              description="No projects yet. Create a project and add the URL you want to watch."
              action={
                canCreate ? (
                  <Button asChild size="sm">
                    <Link href={`/o/${orgSlug}/projects/new`}>Create project</Link>
                  </Button>
                ) : undefined
              }
            />
          }
        />
      )}
    </div>
  );
}
