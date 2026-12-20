"use client";

import { DetailSkeleton, ListSkeleton } from "@/components/feedback/loading-skeletons";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Code2, GitCommitHorizontal, Rocket } from "lucide-react";
import { toast } from "sonner";
import { ErrorState } from "@/components/feedback/error-state";
import { RelativeTime } from "@/components/feedback/relative-time";
import { AnalysisPanel } from "@/components/incidents/analysis-panel";
import { IncidentHeader } from "@/components/incidents/incident-header";
import { IncidentTimeline } from "@/components/incidents/incident-timeline";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";
import { useActiveOrg } from "@/hooks/use-active-org";
import { ApiError } from "@/lib/api/errors";
import {
  addIncidentNote,
  incidentDetailQueryOptions,
  incidentEventsQueryOptions,
  incidentKeys,
  updateIncidentStatus,
  type IncidentStatus,
} from "@/lib/api/queries/incidents";
import { incidentSuggestionsQueryOptions } from "@/lib/api/queries/suggestions";
import { can } from "@/lib/permissions";

export default function IncidentDetailPage() {
  const params = useParams<{ orgSlug: string; incidentId: string }>();
  const queryClient = useQueryClient();
  const { org } = useActiveOrg();

  const [noteText, setNoteText] = useState("");
  const [updating, setUpdating] = useState(false);
  const [addingNote, setAddingNote] = useState(false);

  const incidentQuery = useQuery(incidentDetailQueryOptions(params.incidentId));
  const eventsQuery = useQuery(incidentEventsQueryOptions(params.incidentId));
  const suggestionsQuery = useQuery(incidentSuggestionsQueryOptions(params.incidentId));

  if (incidentQuery.isLoading) {
    return <DetailSkeleton />;
  }
  if (incidentQuery.error) {
    return (
      <ErrorState
        error={incidentQuery.error}
        onRetry={() => void incidentQuery.refetch()}
      />
    );
  }

  const incident = incidentQuery.data;
  if (!incident) return null;

  const canManage = can(org?.role, "manage_incidents");
  const canRunAi = can(org?.role, "run_ai");
  const canGenerateSuggestions = can(org?.role, "generate_suggestions");

  async function handleTransition(targetStatus: IncidentStatus, note?: string) {
    if (!incident) return;
    setUpdating(true);
    try {
      await updateIncidentStatus(incident.id, { status: targetStatus, note: note ?? null });
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: incidentKeys.detail(incident.id) }),
        queryClient.invalidateQueries({ queryKey: incidentKeys.events(incident.id) }),
      ]);
      toast.success(
        targetStatus === "acknowledged" ? "Incident acknowledged." : "Incident resolved."
      );
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to update incident.");
    } finally {
      setUpdating(false);
    }
  }

  async function handleAddNote(e: React.FormEvent) {
    e.preventDefault();
    if (!incident || !noteText.trim()) return;
    setAddingNote(true);
    try {
      await addIncidentNote(incident.id, noteText.trim());
      setNoteText("");
      await queryClient.invalidateQueries({ queryKey: incidentKeys.events(incident.id) });
      toast.success("Note added");
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : "Failed to add note.");
    } finally {
      setAddingNote(false);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <Link
          href={`/o/${params.orgSlug}/incidents`}
          className="inline-flex items-center gap-1.5 text-sm text-muted hover:text-text"
        >
          <ArrowLeft className="h-4 w-4" />
          <span>Back to incidents</span>
        </Link>
      </div>

      <IncidentHeader
        incident={incident}
        orgSlug={params.orgSlug}
        canManage={canManage}
        updating={updating}
        onTransition={handleTransition}
      />

      {incident.deployment && (
        <Card className="border-accent/30 bg-surface">
          <CardContent className="flex flex-col justify-between gap-3 py-4 sm:flex-row sm:items-center">
            <div className="space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <Rocket className="h-4 w-4 text-accent" />
                <span className="text-sm font-medium text-text">Suspected deployment</span>
                <Badge variant="secondary">correlation</Badge>
                <Badge variant="default">{incident.deployment.environment}</Badge>
              </div>
              <p className="text-sm text-muted">
                {incident.deployment.commit_message ||
                  `Deployment ${incident.deployment.external_id}`}
              </p>
              <div className="flex flex-wrap items-center gap-3 text-xs text-muted">
                {incident.deployment.commit_sha && (
                  <span className="inline-flex items-center gap-1 font-mono">
                    <GitCommitHorizontal className="h-3.5 w-3.5" />
                    {incident.deployment.commit_sha.slice(0, 7)}
                  </span>
                )}
                {incident.deployment.commit_author && (
                  <span>by {incident.deployment.commit_author}</span>
                )}
                {incident.deployment.finished_at && (
                  <span>
                    deployed <RelativeTime value={incident.deployment.finished_at} />
                  </span>
                )}
              </div>
            </div>
            <Button asChild variant="outline" size="sm" className="shrink-0">
              <Link
                href={`/o/${params.orgSlug}/projects/${incident.project_id}/deployments/${incident.deployment.id}`}
              >
                Inspect deployment
              </Link>
            </Button>
          </CardContent>
        </Card>
      )}

      <div className="grid gap-6 lg:grid-cols-12">
        <div className="min-w-0 space-y-6 lg:col-span-7">
          <Card>
            <CardHeader>
              <CardTitle>Timeline</CardTitle>
            </CardHeader>
            <CardContent className="space-y-6">
              {eventsQuery.isLoading ? (
                <ListSkeleton rows={3} />
              ) : eventsQuery.error ? (
                <ErrorState
                  error={eventsQuery.error}
                  onRetry={() => void eventsQuery.refetch()}
                />
              ) : (
                <IncidentTimeline events={eventsQuery.data ?? []} />
              )}

              {canManage && (
                <form
                  onSubmit={(e) => void handleAddNote(e)}
                  className="space-y-3 border-t border-border pt-4"
                >
                  <Textarea
                    id="incident-investigation-note"
                    name="investigation_note"
                    aria-label="Investigation note"
                    value={noteText}
                    onChange={(e) => setNoteText(e.target.value)}
                    placeholder="Post an investigation note or status update…"
                    rows={3}
                    maxLength={2000}
                  />
                  <div className="flex justify-end">
                    <Button
                      type="submit"
                      size="sm"
                      disabled={addingNote || !noteText.trim()}
                    >
                      {addingNote && <Spinner />}
                      {addingNote ? "Adding note…" : "Add note"}
                    </Button>
                  </div>
                </form>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>Details</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3 text-sm">
              <div>
                <p className="text-xs text-muted">Deduplication key</p>
                <p className="break-all font-mono text-xs text-text">{incident.dedup_key}</p>
              </div>
              {incident.resolution && (
                <div>
                  <p className="text-xs text-muted">Resolution mode</p>
                  <p className="capitalize text-text">{incident.resolution}</p>
                </div>
              )}
              {incident.monitor_id && (
                <div className="pt-2">
                  <Button asChild variant="outline" size="sm" className="w-full">
                    <Link
                      href={`/o/${params.orgSlug}/projects/${incident.project_id}/monitors/${incident.monitor_id}`}
                    >
                      Inspect monitor checks
                    </Link>
                  </Button>
                </div>
              )}
            </CardContent>
          </Card>
        </div>

        <div className="min-w-0 space-y-6 lg:col-span-5">
          <AnalysisPanel
            orgSlug={params.orgSlug}
            projectId={incident.project_id}
            incidentId={incident.id}
            canRunAi={canRunAi}
            canGenerateSuggestions={canGenerateSuggestions}
          />

          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <Code2 className="h-4 w-4 text-accent" />
                <span>Code suggestions</span>
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              {suggestionsQuery.isLoading ? (
                <ListSkeleton rows={1} />
              ) : (suggestionsQuery.data ?? []).length === 0 ? (
                <p className="text-xs text-muted">
                  No code suggestions generated for this incident yet.
                </p>
              ) : (
                <ul className="space-y-2">
                  {(suggestionsQuery.data ?? []).map((sug) => (
                    <li
                      key={sug.id}
                      className="flex flex-col items-start justify-between gap-3 rounded-lg border border-border bg-background px-3 py-2.5 text-xs sm:flex-row sm:items-center"
                    >
                      <div className="space-y-1">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Badge
                            variant={
                              sug.status === "ready" || sug.status === "pr_created"
                                ? "success"
                                : sug.status === "failed"
                                  ? "destructive"
                                  : "secondary"
                            }
                          >
                            {sug.status}
                          </Badge>
                          {sug.risk && <Badge variant="secondary">Risk: {sug.risk}</Badge>}
                        </div>
                        <p className="text-muted">
                          Hypothesis #{sug.hypothesis_index + 1} ·{" "}
                          <RelativeTime value={sug.created_at} />
                        </p>
                      </div>
                      <Button asChild variant="outline" size="sm">
                        <Link href={`/o/${params.orgSlug}/suggestions/${sug.id}`}>Review diff</Link>
                      </Button>
                    </li>
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}
