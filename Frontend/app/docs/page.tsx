"use client";

import { useRouter } from "next/navigation";
import { ArrowLeft, BookOpen, GitBranch, KeyRound, ShieldCheck, Webhook } from "lucide-react";
import { useCurrentUser } from "@/hooks/use-current-user";

const CI_SNIPPET = `- name: Notify StackWatch
  if: always()
  run: |
    curl -sS -X POST "$STACKWATCH_URL/api/v1/ingest/deployments" \\
      -H "Authorization: Bearer $STACKWATCH_DEPLOY_TOKEN" \\
      -H "Content-Type: application/json" \\
      -d "{\\"external_id\\":\\"run-\${{ github.run_id }}\\",\\"environment\\":\\"production\\",\\"status\\":\\"\${{ job.status == 'success' && 'success' || 'failure' }}\\",\\"commit_sha\\":\\"\${{ github.sha }}\\",\\"ref\\":\\"\${{ github.ref_name }}\\"}"
  env:
    STACKWATCH_URL: \${{ vars.STACKWATCH_URL }}
    STACKWATCH_DEPLOY_TOKEN: \${{ secrets.STACKWATCH_DEPLOY_TOKEN }}`;

export default function DocsPage() {
  const router = useRouter();
  const { organizations } = useCurrentUser();
  const fallbackHref = organizations[0] ? `/o/${organizations[0].slug}` : "/";

  function handleBack() {
    if (
      typeof window !== "undefined" &&
      window.history.length > 1 &&
      document.referrer.startsWith(window.location.origin)
    ) {
      router.back();
      return;
    }
    router.push(fallbackHref);
  }

  return (
    <main className="mx-auto max-w-4xl space-y-10 px-6 py-10 text-text">
      <div className="space-y-3 border-b border-border pb-6">
        <button
          type="button"
          onClick={handleBack}
          className="inline-flex cursor-pointer items-center gap-1.5 text-sm text-muted transition-colors hover:text-text"
        >
          <ArrowLeft className="h-4 w-4" />
          <span>Back to StackWatch</span>
        </button>
        <div className="flex items-center gap-2.5">
          <BookOpen className="h-6 w-6 text-accent" />
          <h1 className="text-3xl font-semibold tracking-tight">StackWatch Documentation</h1>
        </div>
        <p className="text-sm text-muted">
          Setup, GitHub App permissions, deployment ingest tokens, monitoring verification, and
          security architecture.
        </p>
      </div>

      <section id="getting-started" className="space-y-2.5">
        <h2 className="text-xl font-semibold">1. Getting Started</h2>
        <p className="text-sm leading-relaxed text-muted">
          Create an organization and project, add HTTP or SSL monitors (60s+ interval), connect your
          GitHub repository or CI deploy token, and configure Discord or Email notification channels.
          When a deployment triggers a latency or availability regression, StackWatch links the
          deployment commit, produces an evidence-backed root cause analysis, and opens an optional
          draft pull request only after explicit admin confirmation.
        </p>
      </section>

      <section id="github-permissions" className="space-y-3">
        <h2 className="flex items-center gap-2 text-xl font-semibold">
          <GitBranch className="h-5 w-5 text-accent" />
          <span>2. GitHub Permissions Explained</span>
        </h2>
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="rounded-xl border border-border bg-surface p-4 text-sm">
            <h3 className="font-semibold text-text">StackWatch Core App</h3>
            <p className="mt-1 text-xs text-muted">
              Metadata (read) and Deployments (read). Subscribes only to deployment and
              deployment_status events. Never requests repository Contents write access.
            </p>
          </div>
          <div className="rounded-xl border border-border bg-surface p-4 text-sm">
            <h3 className="font-semibold text-text">StackWatch Code Access App (Opt-in)</h3>
            <p className="mt-1 text-xs text-muted">
              Contents and Pull Requests, authorized per project with either <code>read</code> or{" "}
              <code>read_write</code> grants. Never requests GitHub Actions <code>workflows</code>{" "}
              write permission and never merges PRs or pushes to existing branches.
            </p>
          </div>
        </div>
      </section>

      <section id="deploy-token-ci" className="space-y-3">
        <h2 className="flex items-center gap-2 text-xl font-semibold">
          <KeyRound className="h-5 w-5 text-accent" />
          <span>3. Deploy-Token CI Example</span>
        </h2>
        <p className="text-sm text-muted">
          Generate a scoped project deploy token (`swd_...`) in Project Settings and call{" "}
          <code>/api/v1/ingest/deployments</code> from GitHub Actions or any CI pipeline (or{" "}
          <code>POST /api/v1/ingest/error-events</code> from application middleware to feed redacted
          stack traces into AI incident analysis):
        </p>
        <pre
          tabIndex={0}
          className="overflow-x-auto rounded-xl border border-border bg-surface p-4 font-mono text-xs text-text focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          <code>{CI_SNIPPET}</code>
        </pre>
      </section>

      <section id="outbound-checks" className="space-y-2.5">
        <h2 className="flex items-center gap-2 text-xl font-semibold">
          <Webhook className="h-5 w-5 text-accent" />
          <span>4. Outbound IPs &amp; Monitor Verification</span>
        </h2>
        <p className="text-sm leading-relaxed text-muted">
          HTTP and SSL probes identify themselves via <code>User-Agent: StackWatch-Monitor/1.0</code>.
          All monitor URLs pass strict SSRF validation (public HTTP/HTTPS only, DNS resolution with
          IP pinning, redirect re-validation, and private/metadata range blocks).
        </p>
      </section>

      <section id="security" className="space-y-2.5">
        <h2 className="flex items-center gap-2 text-xl font-semibold">
          <ShieldCheck className="h-5 w-5 text-status-up" />
          <span>5. Security &amp; Responsible Disclosure</span>
        </h2>
        <p className="text-sm leading-relaxed text-muted">
          Sensitive credentials, monitor headers, and notification webhooks are encrypted at rest
          with Fernet (`ENCRYPTION_KEYS`), redacted in logs and AI prompts, and protected by strict
          tenant isolation and CSP nonces. Security contact metadata is served at{" "}
          <a href="/.well-known/security.txt" className="text-accent underline">
            /.well-known/security.txt
          </a>
          .
        </p>
      </section>
    </main>
  );
}
