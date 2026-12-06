"use client";

import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { ErrorState } from "@/components/feedback/error-state";
import { PageHeader } from "@/components/layout/page-header";
import { ProjectTabs } from "@/components/layout/project-tabs";
import { Skeleton } from "@/components/ui/skeleton";
import { projectDetailQueryOptions } from "@/lib/api/queries/projects";

export default function ProjectLayout({ children }: { children: React.ReactNode }) {
  const params = useParams<{ orgSlug: string; projectId: string }>();
  const projectQuery = useQuery(projectDetailQueryOptions(params.projectId));

  if (projectQuery.isLoading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-10 w-64" />
        <Skeleton className="h-9 w-full" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }

  if (projectQuery.error) {
    return <ErrorState error={projectQuery.error} onRetry={() => void projectQuery.refetch()} />;
  }

  const project = projectQuery.data;
  if (!project) return null;

  return (
    <div className="space-y-6">
      <div className="space-y-4">
        <PageHeader
          title={project.name}
          description={project.production_url || `${project.environment} environment`}
          breadcrumbs={[
            { label: "Projects", href: `/o/${params.orgSlug}/projects` },
            { label: project.name },
          ]}
        />
        <ProjectTabs orgSlug={params.orgSlug} projectId={params.projectId} />
      </div>
      {children}
    </div>
  );
}
