import Link from "next/link";
import {
  Bell,
  FileText,
  GitCommitHorizontal,
  Globe,
  Lightbulb,
  ShieldCheck,
  type LucideIcon,
} from "lucide-react";
import { BrandWordmark } from "@/components/layout/brand";
import { ThemeToggle } from "@/components/layout/theme-toggle";
import { ProductPreview } from "@/components/marketing/product-preview";
import { Button } from "@/components/ui/button";

const CAPABILITIES: { icon: LucideIcon; title: string; body: string }[] = [
  {
    icon: Globe,
    title: "Website and API checks",
    body: "GET or POST on a schedule, with headers, request bodies, assertions and latency thresholds.",
  },
  {
    icon: GitCommitHorizontal,
    title: "Deploy correlation",
    body: "GitHub deployments, workflow runs and pushes line up against every incident, so the cause is one click away.",
  },
  {
    icon: Lightbulb,
    title: "Root-cause analysis",
    body: "Ranked hypotheses with the evidence behind them, and an optional code fix proposed as a pull request.",
  },
  {
    icon: Bell,
    title: "Alerts that stay quiet",
    body: "Email, Slack, Discord or webhooks, with a five-minute cooldown on bursts and a notice when things recover.",
  },
  {
    icon: ShieldCheck,
    title: "SSL certificates",
    body: "Expiry, issuer and SANs tracked for every monitored host, with a warning well before a certificate lapses.",
  },
  {
    icon: FileText,
    title: "Status pages and reports",
    body: "A public status page for clients, plus PDF, CSV and JSON reports of uptime and latency over 90 days.",
  },
];

export default function HomePage() {
  return (
    <div className="flex min-h-screen flex-col bg-background">
      {/* Navigation */}
      <header className="sticky top-0 z-30 border-b border-transparent bg-background/80 backdrop-blur-md">
        <div className="mx-auto flex h-16 max-w-[1200px] items-center justify-between gap-4 px-5 sm:px-8">
          <Link href="/" aria-label="StackWatch home" className="rounded-md">
            <BrandWordmark />
          </Link>
          <nav className="flex items-center gap-1 sm:gap-2" aria-label="Main">
            <Link
              href="/docs"
              className="hidden rounded-md px-2.5 py-1.5 text-sm text-muted transition-colors duration-150 hover:text-text sm:inline-flex"
            >
              Docs
            </Link>
            <Link
              href="/login"
              className="whitespace-nowrap rounded-md px-2.5 py-1.5 text-sm text-muted transition-colors duration-150 hover:text-text"
            >
              Sign in
            </Link>
            <div className="hidden sm:block">
              <ThemeToggle />
            </div>
            <Button asChild size="sm" className="ml-1">
              <Link href="/signup">Create account</Link>
            </Button>
          </nav>
        </div>
      </header>

      <main className="flex-1">
        {/* Hero */}
        <section className="mx-auto grid max-w-[1200px] items-center gap-12 px-5 pt-12 pb-20 sm:px-8 lg:min-h-[calc(100vh-64px)] lg:grid-cols-[minmax(0,1fr)_minmax(0,1.05fr)] lg:gap-16 lg:py-16">
          <div className="sw-page-enter max-w-xl">
            <p className="mb-5 inline-flex items-center gap-2 text-[13px] text-muted">
              <span className="relative inline-block h-2 w-2 rounded-full bg-current text-status-up" />
              Website, API and SSL monitoring
            </p>
            <h1 className="text-[40px] leading-[1.06] font-medium tracking-[-0.03em] text-text sm:text-[52px] lg:text-[56px]">
              Know the moment your site breaks, and which deploy broke it
            </h1>
            <p className="mt-6 max-w-[36rem] text-lg leading-7 text-muted">
              StackWatch checks your sites and APIs around the clock, alerts your team the minute
              something fails, and lines every outage up with the GitHub deploy that came before it.
            </p>
            <div className="mt-8 flex flex-wrap items-center gap-3">
              <Button asChild size="lg">
                <Link href="/signup">Start monitoring</Link>
              </Button>
              <Button asChild size="lg" variant="outline">
                <Link href="/docs">Read the docs</Link>
              </Button>
            </div>
          </div>

          <div className="sw-page-enter [animation-delay:120ms] lg:pl-4">
            <ProductPreview />
          </div>
        </section>

        {/* Capabilities */}
        <section className="border-t border-border bg-surface/60">
          <div className="mx-auto max-w-[1200px] px-5 py-20 sm:px-8 lg:py-24">
            <div className="max-w-2xl">
              <h2 className="text-[28px] leading-tight font-medium tracking-[-0.02em] text-text sm:text-[32px]">
                Everything a small team needs on call
              </h2>
              <p className="mt-3 text-base leading-6 text-muted">
                Checks run in the background whether or not anyone has the site open. When something
                fails, you get the alert, the deploy and a likely cause together.
              </p>
            </div>
            <div className="mt-12 grid gap-x-10 gap-y-10 sm:grid-cols-2 lg:grid-cols-3">
              {CAPABILITIES.map(({ icon: Icon, title, body }) => (
                <div key={title} className="border-t border-border pt-5">
                  <Icon className="h-[18px] w-[18px] text-subtle" strokeWidth={1.5} />
                  <h3 className="mt-4 text-[15px] font-medium text-text">{title}</h3>
                  <p className="mt-1.5 text-sm leading-6 text-muted">{body}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* Closing call to action */}
        <section className="border-t border-border">
          <div className="mx-auto flex max-w-[1200px] flex-col items-start justify-between gap-6 px-5 py-16 sm:px-8 md:flex-row md:items-center">
            <div>
              <h2 className="text-2xl font-medium tracking-[-0.015em] text-text">
                Add your first monitor in a minute
              </h2>
              <p className="mt-2 text-sm text-muted">
                Paste a URL, pick an interval, choose where alerts go.
              </p>
            </div>
            <div className="flex gap-3">
              <Button asChild size="lg">
                <Link href="/signup">Create account</Link>
              </Button>
              <Button asChild size="lg" variant="ghost">
                <Link href="/login">Sign in</Link>
              </Button>
            </div>
          </div>
        </section>
      </main>

      <footer className="border-t border-border">
        <div className="mx-auto flex max-w-[1200px] flex-wrap items-center justify-between gap-4 px-5 py-6 text-[13px] text-subtle sm:px-8">
          <BrandWordmark markClassName="h-5 w-5" className="[&>span:last-child]:text-sm" />
          <div className="flex items-center gap-5">
            <Link href="/docs" className="transition-colors duration-150 hover:text-text">
              Docs
            </Link>
            <Link href="/login" className="transition-colors duration-150 hover:text-text">
              Sign in
            </Link>
            <Link href="/signup" className="transition-colors duration-150 hover:text-text">
              Create account
            </Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
