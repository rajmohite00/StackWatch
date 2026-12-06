"use client";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useActiveOrg } from "@/hooks/use-active-org";

export default function OrgOverviewPage() {
  const { org } = useActiveOrg();

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold text-text">Overview</h1>
        <p className="text-sm text-muted">
          Workspace: <span className="font-medium text-text">{org?.name}</span> (role: {org?.role})
        </p>
      </div>
      <Card>
        <CardHeader>
          <CardTitle>No projects yet</CardTitle>
        </CardHeader>
        <CardContent>
          <p className="text-sm text-muted">
            Projects and synthetic monitors are added in Phases 2 and 3. Use the sidebar to manage
            organization settings and members.
          </p>
        </CardContent>
      </Card>
    </div>
  );
}
