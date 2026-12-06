"use client";

import type { ReactNode } from "react";
import { PageHeader } from "@/components/layout/page-header";
import { SettingsTabs } from "@/components/layout/settings-tabs";
import { useActiveOrg } from "@/hooks/use-active-org";

export default function OrgSettingsLayout({ children }: { children: ReactNode }) {
  const { org, orgSlug } = useActiveOrg();

  return (
    <div className="space-y-6">
      <PageHeader
        title="Organization settings"
        description={org ? `Manage workspace configuration for ${org.name}` : undefined}
      />
      <SettingsTabs orgSlug={orgSlug} role={org?.role} />
      {children}
    </div>
  );
}
