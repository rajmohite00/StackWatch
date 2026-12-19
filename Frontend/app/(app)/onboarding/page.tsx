"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useActiveOrg } from "@/hooks/use-active-org";
import { ApiError } from "@/lib/api/errors";
import { createProject, projectKeys } from "@/lib/api/queries/projects";

export default function OnboardingPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const { org } = useActiveOrg();
  const [name, setName] = useState("");
  const [productionUrl, setProductionUrl] = useState("");
  const [environment, setEnvironment] = useState("production");
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  if (!org) return null;

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!org) return;
    setErrorMsg(null);
    setSubmitting(true);
    try {
      const project = await createProject(org.id, {
        name,
        production_url: productionUrl.trim() || null,
        environment,
      });
      await queryClient.invalidateQueries({ queryKey: projectKeys.list(org.id) });
      await queryClient.invalidateQueries({ queryKey: projectKeys.overview(org.id) });
      toast.success(`Project "${project.name}" created.`);
      router.push(`/o/${org.slug}/projects/${project.id}`);
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : "Failed to create project.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="mx-auto max-w-lg py-12 px-4">
      <Card>
        <CardHeader>
          <CardTitle>Create your first project</CardTitle>
          <CardDescription>
            Group your production URLs, monitors, and deployments under{" "}
            <span className="font-medium text-text">{org.name}</span>.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
            {errorMsg && (
              <p
                role="alert"
                className="sw-fade-in rounded-lg border border-status-down/20 bg-status-down-soft px-3 py-2.5 text-sm text-status-down"
              >
                {errorMsg}
              </p>
            )}
            <div className="space-y-1.5">
              <Label htmlFor="onb-name">Project name</Label>
              <Input
                id="onb-name"
                required
                maxLength={80}
                placeholder="Shop"
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="onb-url">Production URL</Label>
              <Input
                id="onb-url"
                type="url"
                placeholder="https://shop.example.com"
                value={productionUrl}
                onChange={(e) => setProductionUrl(e.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="onb-env">Environment</Label>
              <Input
                id="onb-env"
                required
                maxLength={40}
                value={environment}
                onChange={(e) => setEnvironment(e.target.value)}
              />
            </div>
            <Button type="submit" className="w-full" disabled={submitting}>
              {submitting && <Spinner />}
              {submitting ? "Creating project…" : "Create project"}
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
