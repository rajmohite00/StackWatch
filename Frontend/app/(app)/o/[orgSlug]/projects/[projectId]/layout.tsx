"use client";

import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { ErrorState } from "@/components/feedback/error-state";
import { DetailSkeleton, PageHeaderSkeleton } from "@/components/feedback/loading-skeletons";
import { PageHeader } from "@/components/layout/page-header";
import { ProjectTabs } from "@/components/layout/project-tabs";
import { Skeleton } from "@/components/ui/skeleton";
import { projectDetailQueryOptions } from "@/lib/api/queries/projects";

export default function ProjectLayout({ children }: { children: React.ReactNode }) {
  const params = useParams<{ orgSlug: string; projectId: string }>();
  const projectQuery = useQuery(projectDetailQueryOptions(params.projectId));

  if (projectQuery.isLoading) {
    return (
      <div className="space-y-6">
        <div className="space-y-4">
          <PageHeaderSkeleton withAction={false} />
          <div className="flex gap-4 border-b border-border pb-2.5">
            {[64, 72, 92, 60].map((w) => (
              <Skeleton key={w} className="h-3.5" style={{ width: w }} />
            ))}
          </div>
        </div>
        <DetailSkeleton withHeader={false} />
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
