"use client";

import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, CreditCard } from "lucide-react";
import { toast } from "sonner";
import { ErrorState } from "@/components/feedback/error-state";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useActiveOrg } from "@/hooks/use-active-org";
import { ApiError } from "@/lib/api/errors";
import { authKeys } from "@/lib/api/queries/auth";
import {
  orgBillingQueryOptions,
  orgKeys,
  type PlanTier,
  updateOrganizationPlan,
} from "@/lib/api/queries/organizations";
import { can } from "@/lib/permissions";

function UsageMeter({ label, used, limit }: { label: string; used: number; limit: number }) {
  const pct = limit > 0 ? Math.min(100, Math.round((used / limit) * 100)) : 0;
  return (
    <div className="space-y-1.5 rounded-lg border border-border p-3">
      <div className="flex items-center justify-between text-xs">
        <span className="font-medium text-text">{label}</span>
        <span className="font-mono text-muted">
          {used} / {limit}
        </span>
      </div>
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-border">
        <div
          className={`h-full rounded-full ${pct >= 90 ? "bg-status-down" : "bg-accent"}`}
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  );
}

export default function OrgBillingPage() {
  const queryClient = useQueryClient();
  const { org } = useActiveOrg();
  const orgId = org?.id ?? "";
  const isOwner = can(org?.role, "manage_org_owner");

  const billingQuery = useQuery({
    ...orgBillingQueryOptions(orgId),
    enabled: Boolean(orgId),
  });

  const [billingEmail, setBillingEmail] = useState("");
  const [updatingTier, setUpdatingTier] = useState<PlanTier | null>(null);
  const [savingEmail, setSavingEmail] = useState(false);

  const billing = billingQuery.data;

  useEffect(() => {
    if (billing) {
      setBillingEmail(billing.billing_email ?? "");
    }
  }, [billing]);

  if (!org) return null;

  async function handlePlanChange(tier: PlanTier) {
    if (!org) return;
    setUpdatingTier(tier);
    try {
      await updateOrganizationPlan(org.id, {
        plan_tier: tier,
        billing_email: billingEmail.trim() || null,
      });
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: orgKeys.billing(org.id) }),
        queryClient.invalidateQueries({ queryKey: authKeys.me }),
      ]);
      toast.success(`Switched organization plan to ${tier.toUpperCase()}.`);
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to update organization plan.");
    } finally {
      setUpdatingTier(null);
    }
  }

  async function handleSaveBillingEmail(e: React.FormEvent) {
    e.preventDefault();
    if (!org || !billing) return;
    setSavingEmail(true);
    try {
      await updateOrganizationPlan(org.id, {
        plan_tier: billing.plan_tier,
        billing_email: billingEmail.trim() || null,
      });
      await queryClient.invalidateQueries({ queryKey: orgKeys.billing(org.id) });
      toast.success("Billing contact updated");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to update billing email.");
    } finally {
      setSavingEmail(false);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold text-text">Billing &amp; plans</h1>
        <p className="text-sm text-muted">
          Inspect live quota usage, billing contact details, and subscription tier limits.
        </p>
      </div>

      {billingQuery.error ? (
        <ErrorState error={billingQuery.error} onRetry={() => void billingQuery.refetch()} />
      ) : billing ? (
        <>
          <Card>
            <CardHeader>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <CardTitle className="flex items-center gap-2">
                    <CreditCard className="h-4 w-4 text-accent" />
                    <span>Current subscription</span>
                  </CardTitle>
                  <CardDescription>
                    Plan limits apply across projects, synthetic monitors, AI analyses, and reports.
                  </CardDescription>
                </div>
                <div className="flex items-center gap-2">
                  <Badge variant="default" className="capitalize">
                    {billing.plan_tier}
                  </Badge>
                  <Badge variant={billing.billing_status === "active" ? "success" : "warning"}>
                    {billing.billing_status}
                  </Badge>
                </div>
              </div>
            </CardHeader>
            <CardContent className="space-y-4">
              <form onSubmit={(e) => void handleSaveBillingEmail(e)} className="flex flex-wrap items-end gap-3">
                <div className="min-w-[240px] flex-1 space-y-1.5">
                  <Label htmlFor="billing-email">Billing email</Label>
                  <Input
                    id="billing-email"
                    type="email"
                    placeholder="billing@company.com"
                    disabled={!isOwner}
                    value={billingEmail}
                    onChange={(e) => setBillingEmail(e.target.value)}
                  />
                </div>
                {isOwner && (
                  <Button type="submit" variant="outline" disabled={savingEmail}>
                    {savingEmail && <Spinner />}
                    {savingEmail ? "Saving…" : "Save email"}
                  </Button>
                )}
              </form>

              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <UsageMeter
                  label="Members"
                  used={billing.usage.members}
                  limit={billing.limits.members_per_organization}
                />
                <UsageMeter
                  label="Projects"
                  used={billing.usage.projects}
                  limit={billing.limits.projects_per_organization}
                />
                <UsageMeter
                  label="Monitors"
                  used={billing.usage.monitors}
                  limit={billing.limits.monitors_per_organization}
                />
                <UsageMeter
                  label="Alert channels"
                  used={billing.usage.notification_channels}
                  limit={billing.limits.notification_channels_per_organization}
                />
                <UsageMeter
                  label="AI analyses (today)"
                  used={billing.usage.ai_analyses_today}
                  limit={billing.limits.ai_analyses_per_day}
                />
                <UsageMeter
                  label="Code suggestions (today)"
                  used={billing.usage.code_suggestions_today}
                  limit={billing.limits.code_suggestions_per_day}
                />
                <UsageMeter
                  label="Reports (24h)"
                  used={billing.usage.reports_today}
                  limit={billing.limits.reports_per_day}
                />
                <div className="flex flex-col justify-between rounded-lg border border-border p-3">
                  <span className="text-xs font-medium text-text">Min check interval</span>
                  <span className="font-mono text-sm font-semibold text-text">
                    {billing.limits.min_check_interval_seconds}s
                  </span>
                </div>
              </div>
            </CardContent>
          </Card>

          <div className="grid gap-4 lg:grid-cols-3">
            {billing.available_plans.map((plan) => {
              const isCurrent = plan.tier === billing.plan_tier;
              return (
                <Card
                  key={plan.tier}
                  className={isCurrent ? "border-accent ring-1 ring-accent/30" : undefined}
                >
                  <CardHeader>
                    <div className="flex items-center justify-between gap-2">
                      <CardTitle>{plan.name}</CardTitle>
                      {isCurrent && <Badge variant="success">Current</Badge>}
                    </div>
                    <CardDescription>{plan.description}</CardDescription>
                    <p className="pt-2 text-2xl font-semibold text-text">
                      ${plan.price_monthly_usd}
                      <span className="text-xs font-normal text-muted"> / month</span>
                    </p>
                  </CardHeader>
                  <CardContent className="space-y-4">
                    <ul className="space-y-1.5 text-xs text-muted">
                      <li className="flex items-center gap-2">
                        <Check className="h-3.5 w-3.5 text-status-up" />
                        <span>{plan.limits.projects_per_organization} projects</span>
                      </li>
                      <li className="flex items-center gap-2">
                        <Check className="h-3.5 w-3.5 text-status-up" />
                        <span>{plan.limits.monitors_per_organization} monitors</span>
                      </li>
                      <li className="flex items-center gap-2">
                        <Check className="h-3.5 w-3.5 text-status-up" />
                        <span>{plan.limits.members_per_organization} members</span>
                      </li>
                      <li className="flex items-center gap-2">
                        <Check className="h-3.5 w-3.5 text-status-up" />
                        <span>{plan.limits.ai_analyses_per_day} AI analyses / day</span>
                      </li>
                      <li className="flex items-center gap-2">
                        <Check className="h-3.5 w-3.5 text-status-up" />
                        <span>{plan.limits.min_check_interval_seconds}s min check interval</span>
                      </li>
                    </ul>
                    <Button
                      type="button"
                      variant={isCurrent ? "outline" : "default"}
                      className="w-full"
                      disabled={isCurrent || !isOwner || updatingTier !== null}
                      onClick={() => void handlePlanChange(plan.tier)}
                    >
                      {isCurrent
                        ? "Active plan"
                        : !isOwner
                          ? "Owner role required"
                          : updatingTier === plan.tier
                            ? "Updating…"
                            : `Switch to ${plan.name}`}
                    </Button>
                  </CardContent>
                </Card>
              );
            })}
          </div>
        </>
      ) : null}
    </div>
  );
}
