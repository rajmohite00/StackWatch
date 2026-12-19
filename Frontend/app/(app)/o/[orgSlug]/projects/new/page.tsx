"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { PageHeader } from "@/components/layout/page-header";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { useActiveOrg } from "@/hooks/use-active-org";
import { ApiError } from "@/lib/api/errors";
import { createProject, projectKeys } from "@/lib/api/queries/projects";

export default function NewProjectPage() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const { org, orgSlug } = useActiveOrg();
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [productionUrl, setProductionUrl] = useState("");
  const [environment, setEnvironment] = useState("production");
  const [description, setDescription] = useState("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  if (!org) return null;

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!org) return;
    setErrorMsg(null);
    setSubmitting(true);
    try {
      const created = await createProject(org.id, {
        name,
        slug: slug.trim() || null,
        production_url: productionUrl.trim() || null,
        environment,
        description: description.trim() || null,
      });
      await queryClient.invalidateQueries({ queryKey: projectKeys.list(org.id) });
      await queryClient.invalidateQueries({ queryKey: projectKeys.overview(org.id) });
      toast.success(`Project "${created.name}" created.`);
      router.push(`/o/${orgSlug}/projects/${created.id}`);
    } catch (err) {
      setErrorMsg(err instanceof ApiError ? err.message : "Failed to create project.");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="max-w-2xl space-y-6">
      <PageHeader
        title="Create project"
        breadcrumbs={[
          { label: "Projects", href: `/o/${orgSlug}/projects` },
          { label: "New" },
        ]}
      />

      <Card>
        <CardContent className="p-6">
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
              <Label htmlFor="proj-name">Name</Label>
              <Input
                id="proj-name"
                required
                maxLength={80}
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="Checkout API"
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="proj-slug">Slug (optional)</Label>
              <Input
                id="proj-slug"
                maxLength={48}
                value={slug}
                onChange={(e) => setSlug(e.target.value)}
                placeholder="checkout-api"
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="proj-url">Production URL (optional)</Label>
              <Input
                id="proj-url"
                type="url"
                value={productionUrl}
                onChange={(e) => setProductionUrl(e.target.value)}
                placeholder="https://api.example.com"
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="proj-env">Environment</Label>
              <Input
                id="proj-env"
                required
                maxLength={40}
                value={environment}
                onChange={(e) => setEnvironment(e.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="proj-desc">Description (optional)</Label>
              <Textarea
                id="proj-desc"
                maxLength={500}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
              />
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <Button asChild variant="outline">
                <Link href={`/o/${orgSlug}/projects`}>Cancel</Link>
              </Button>
              <Button type="submit" disabled={submitting}>
                {submitting && <Spinner />}
                {submitting ? "Creating…" : "Create project"}
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
