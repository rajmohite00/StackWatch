# 05 — Frontend Guide

> **App:** `apps/web` (Next.js App Router, TypeScript, Tailwind CSS, shadcn/ui, Recharts, TanStack Query)
> **Related:** [02-PRD](02-PRD.md) · [04-SYSTEM-ARCHITECTURE](04-SYSTEM-ARCHITECTURE.md) §9 · [08-API-DOCUMENTATION](08-API-DOCUMENTATION.md) · [13-TESTING](13-TESTING.md) §6

## 1. Principles

1. **The frontend is a client of the API.** No database access, no secrets, no business rules. Permission checks in the UI only hide controls; the backend enforces them.
2. **Calm, professional, information-dense.** A tool people open during incidents: clear hierarchy, no decoration that competes with status information.
3. **Every data view has four states:** loading, empty, error, success. No blank screens, no infinite spinners.
4. **Status is never conveyed by color alone** — always a dot/icon plus a text label.
5. **Accessible by default:** keyboard navigation, visible focus, ARIA from Radix primitives, WCAG 2.1 AA contrast.

## 2. Folder structure

```
apps/web/
├─ app/
│  ├─ layout.tsx                    # <html>, fonts, QueryClientProvider, Toaster
│  ├─ (auth)/                       # unauthenticated layout (centered card)
│  │  ├─ login/page.tsx
│  │  ├─ signup/page.tsx
│  │  ├─ forgot-password/page.tsx
│  │  ├─ reset-password/page.tsx
│  │  ├─ verify-email/page.tsx
│  │  ├─ invite/[token]/page.tsx
│  │  └─ confirm-recipient/page.tsx   # opt-in for non-member email recipients
│  ├─ (app)/                        # authenticated layout guard
│  │  ├─ onboarding/page.tsx
│  │  ├─ account/{profile,security}/page.tsx
│  │  └─ o/[orgSlug]/
│  │     ├─ layout.tsx              # AppShell: sidebar + topbar
│  │     ├─ page.tsx                # Overview dashboard
│  │     ├─ projects/...            # see §3
│  │     ├─ incidents/...
│  │     ├─ suggestions/[suggestionId]/page.tsx
│  │     ├─ reports/page.tsx
│  │     ├─ integrations/page.tsx
│  │     └─ settings/{general,members,billing,notifications,audit-log}/page.tsx
│  ├─ print/                        # print-optimized pages (no shell)
│  │  ├─ reports/[reportId]/page.tsx
│  │  └─ incidents/[incidentId]/page.tsx
│  ├─ not-found.tsx
│  └─ error.tsx
├─ components/
│  ├─ ui/                           # shadcn/ui generated primitives (do not add business logic)
│  ├─ layout/                       # AppShell, ThemeProvider, ThemeToggle, Sidebar, Topbar, OrgSwitcher, PageHeader
│  ├─ status/                       # StatusBadge, StatusDot, SeverityBadge, ConfidenceBadge
│  ├─ charts/                       # ResponseTimeChart, UptimeBar, ComparisonChart, Sparkline
│  ├─ deployments/                  # DeploymentTimeline, DeploymentRow, ComparisonTable
│  ├─ incidents/                    # IncidentTimeline, IncidentHeader, EvidenceList, AnalysisPanel
│  ├─ code/                         # DiffViewer, CodeBlock
│  ├─ feedback/                     # EmptyState, ErrorState, LoadingSkeletons, ConfirmDialog, TypedConfirmDialog
│  └─ forms/                        # MonitorForm, AssertionEditor, HeaderEditor, ChannelForm
├─ lib/
│  ├─ api/{client.ts,schema.d.ts,errors.ts,queries/*.ts}
│  ├─ format/{time.ts,duration.ts,numbers.ts}
│  ├─ permissions.ts                # role → UI capability map (mirror of PRD §2)
│  └─ utils.ts                      # cn() etc.
├─ hooks/                           # useCurrentUser, useActiveOrg, useCopyToClipboard
├─ middleware.ts                    # redirects: no session cookie → /login
├─ e2e/                             # Playwright tests
└─ tests/                           # Vitest unit tests
```

## 3. Pages and routes

All authenticated routes live under `/o/[orgSlug]`. The slug identifies the active organization; the API still authorizes by membership on every request.

| Route | Page | Main API calls | Min. role |
|---|---|---|---|
| `/login`, `/signup`, `/forgot-password`, `/reset-password?token=`, `/verify-email?token=` | Auth pages | `/auth/*` | public |
| `/invite/[token]` | Accept invitation (sign in or sign up first) | `POST /invitations/accept` | public→user |
| `/confirm-recipient?token=` | Confirm receiving notification emails (non-members) | `POST /notification-recipients/confirm` | public |
| `/onboarding` | Create first project + first monitor; optional GitHub connect | `POST /organizations/{id}/projects`, `POST /projects/{id}/monitors` | owner |
| `/o/[orgSlug]` | **Overview**: KPI cards, projects table with status & sparkline, open incidents, recent deployments, SSL expiring | `GET /organizations/{id}/overview` | viewer |
| `/o/[orgSlug]/projects` | Projects list | `GET /organizations/{id}/projects` | viewer |
| `/o/[orgSlug]/projects/new` | Create project | `POST /organizations/{id}/projects` | member |
| `/o/[orgSlug]/projects/[projectId]` | **Project overview**: status header, uptime 24h/7d/30d, 90-day UptimeBar, ResponseTimeChart with deployment markers, monitors, recent deployments, open incidents | `GET /projects/{id}`, `/projects/{id}/summary`, `/monitors/{id}/metrics` | viewer |
| `/o/[orgSlug]/projects/[projectId]/monitors/new` | Create monitor with **Test** button | `POST /projects/{id}/monitors`, `POST /projects/{id}/monitors/test` | member |
| `/o/[orgSlug]/projects/[projectId]/monitors/[monitorId]` | **Monitor detail**: current state, metrics, chart (range 24h/7d/30d), check history table, SSL card | `/monitors/{id}`, `/monitors/{id}/metrics`, `/monitors/{id}/checks`, `/monitors/{id}/ssl` | viewer |
| `/o/[orgSlug]/projects/[projectId]/monitors/[monitorId]/edit` | Edit monitor | `PATCH /monitors/{id}` | member |
| `/o/[orgSlug]/projects/[projectId]/deployments` | **Deployment timeline** + table (status, commit, author, verdict) | `GET /projects/{id}/deployments` | viewer |
| `/o/[orgSlug]/projects/[projectId]/deployments/[deploymentId]` | **Before/after comparison** per monitor: ComparisonTable, ComparisonChart, linked incidents | `GET /deployments/{id}`, `/deployments/{id}/comparisons` | viewer |
| `/o/[orgSlug]/projects/[projectId]/settings` | Project details, repository connection, deployment source, **Source code access** grant, deploy tokens, AI toggle, danger zone | `/projects/{id}`, `/projects/{id}/repository`, `/projects/{id}/code-access`, `/projects/{id}/deploy-tokens` | admin for integrations; member for details |
| `/o/[orgSlug]/incidents` | Incident list with filters (status, severity, project, type) | `GET /organizations/{id}/incidents` | viewer |
| `/o/[orgSlug]/incidents/[incidentId]` | **Incident detail**: header with actions (acknowledge/resolve), timeline, AI analysis panel, evidence, suggested deployment, code suggestions list, notes | `/incidents/{id}`, `/incidents/{id}/events`, `/incidents/{id}/analyses` | viewer (actions: member) |
| `/o/[orgSlug]/suggestions/[suggestionId]` | **Code suggestion review**: DiffViewer side-by-side/unified, rationale, risk, tests, PR status & verification, **Create Pull Request** | `/code-suggestions/{id}`, `POST /code-suggestions/{id}/pull-request` | viewer (approve: admin) |
| `/o/[orgSlug]/reports` | Generate and download reports; report history | `/projects/{id}/reports`, `/reports/{id}/download` | viewer |
| `/o/[orgSlug]/integrations` | GitHub: Core App and Code Access App installations, repositories, resync, install buttons | `/organizations/{id}/github/installations`, `/github/install-url` | admin |
| `/o/[orgSlug]/settings/general` | Org name/slug, limits (read-only), delete org | `/organizations/{id}` | owner/admin |
| `/o/[orgSlug]/settings/members` | Members, roles, invitations | `/organizations/{id}/members`, `/invitations` | admin |
| `/o/[orgSlug]/settings/notifications` | Channels (email/Discord), events, project scope, test send, delivery log | `/organizations/{id}/notification-channels`, `/notification-deliveries` | admin |
| `/o/[orgSlug]/settings/audit-log` | Filterable audit log | `/organizations/{id}/audit-logs` | admin |
| `/account/profile` | Name, email (read-only), delete account | `/users/me` | user |
| `/account/security` | Change password, active sessions | `/users/me/password`, `/users/me/sessions` | user |
| `/print/reports/[reportId]`, `/print/incidents/[incidentId]` | Printable report (A4, no navigation, `@media print` styles) | report/incident APIs | viewer |

## 4. Navigation

**Sidebar (desktop ≥ 1024 px, fixed 240 px wide, collapsible to 64 px icons):**

```
[OrgSwitcher ▾]
  Overview
  Projects
  Incidents        (badge: open count)
  Reports
─────────────
  Integrations
  Settings
─────────────
[Help]  [User menu]
```

Inside a project, a **secondary tab bar** under the PageHeader: `Overview · Monitors · Deployments · Settings`.

**Topbar:** breadcrumbs (Org / Project / Page), "last updated 12 s ago" indicator with manual refresh, user menu (Profile, Security, Sign out).

**Mobile (< 1024 px):** sidebar becomes a `Sheet` opened from a menu button in the topbar; project tabs become a horizontally scrollable tab list; tables collapse to stacked cards (see §9).

Guard: `middleware.ts` redirects to `/login?next=...` when the `sw_session` cookie is missing. The `(app)` layout calls `GET /api/v1/auth/me` server-side (forwarding the cookie) and redirects on `401`. Unverified users see a persistent banner and disabled create actions.

## 5. Design system

### 5.1 Visual direction
Light, neutral, precise. Think of a well-made instrument panel: white surfaces on a very light gray canvas, 1 px hairline borders, minimal shadows, one restrained accent color. **No gradients, no glassmorphism, no illustrations of robots/sparkles for AI, no oversized hero headings inside the app.** AI content is distinguished by a small "AI" label and a dashed left border, not by purple gradients.

### 5.2 Color tokens (CSS variables in `app/globals.css`, consumed by Tailwind)

| Token | Value | Use |
|---|---|---|
| `--background` | `#FAFAFA` (zinc-50) | App canvas |
| `--surface` | `#FFFFFF` | Cards, tables, sidebar |
| `--border` | `#E4E4E7` (zinc-200) | Card and table borders, dividers |
| `--border-strong` | `#D4D4D8` (zinc-300) | Inputs |
| `--text` | `#18181B` (zinc-900) | Primary text |
| `--text-muted` | `#71717A` (zinc-500) | Secondary text, axis labels |
| `--primary` | `#18181B` | Primary buttons (near-black) |
| `--accent` | `#2563EB` (blue-600) | Links, focus ring, selected states, deployment markers |
| `--status-up` | `#16A34A` (green-600) | Operational / success |
| `--status-degraded` | `#D97706` (amber-600) | Degraded / warning |
| `--status-down` | `#DC2626` (red-600) | Down / critical / failed |
| `--status-paused` | `#A1A1AA` (zinc-400) | Paused / unknown |
| `--severity-minor` | `#CA8A04` (yellow-600) | Minor severity |
| `--diff-add-bg` / `--diff-del-bg` | `#ECFDF5` / `#FEF2F2` | Diff lines |

Charts use `--accent` for the main series, `--text-muted` for comparison series (dashed), and status colors only for status meaning. Dark theme tokens are defined but not enabled in v1.0.

### 5.3 Typography
- Font: **Inter** (via `next/font`, variable), monospace **JetBrains Mono** for code, SHAs, URLs and numbers in tables (`tabular-nums`).
- Scale: `text-xs` 12 px (meta), `text-sm` 14 px (default body in app), `text-base` 16 px (forms on mobile), `text-lg` 18 px (card titles), `text-xl` 20 px (page titles), `text-2xl` 24 px (KPI values).
- Weights: 400 body, 500 labels/table headers, 600 titles. No weights above 600.

### 5.4 Spacing, radius, elevation
- 4 px grid. Page padding 24 px desktop / 16 px mobile. Card padding 20 px. Gaps between cards 16 px.
- Radius: 8 px cards/buttons/inputs (`rounded-lg`), 6 px badges, full for status dots.
- Shadow: only `shadow-sm` on cards and `shadow-md` on popovers/dialogs.
- Max content width: 1440 px.

### 5.5 Iconography and motion
- lucide-react, 16 px in tables/buttons, 20 px in navigation, stroke 1.75.
- Motion: 150 ms ease-out for hover/press; skeleton shimmer; `prefers-reduced-motion` disables non-essential animation. Status dot for "down" may pulse slowly (disabled under reduced motion).

## 6. Reusable components

| Component | Props (summary) | Notes |
|---|---|---|
| `AppShell` | `children` | Sidebar + Topbar + main; handles mobile sheet |
| `PageHeader` | `title`, `description?`, `actions?`, `breadcrumbs?`, `tabs?` | One per page |
| `StatusBadge` | `status: 'up' \| 'down' \| 'degraded' \| 'paused' \| 'unknown'` | Dot + label ("Operational", "Down", "Degraded", "Paused", "No data") |
| `SeverityBadge` | `severity: 'critical' \| 'major' \| 'minor'` | |
| `IncidentStatusBadge` | `status: 'open' \| 'acknowledged' \| 'resolved'` | |
| `ConfidenceBadge` | `confidence: 'low' \| 'medium' \| 'high'` | Tooltip explains meaning |
| `VerdictBadge` | `verdict: 'improved' \| 'unchanged' \| 'regressed' \| 'insufficient_data'` | |
| `MetricCard` | `label`, `value`, `unit?`, `delta?`, `deltaDirection?`, `loading?` | Delta colored by "good/bad", not "up/down" |
| `UptimeBar` | `days: {date, uptimePct, incidents}[]` | 90 thin bars, tooltip per day; gray when no data |
| `ResponseTimeChart` | `series`, `deployments`, `range`, `thresholdMs?` | Recharts `AreaChart`/`LineChart`, p50 and p95 lines, `ReferenceLine` per deployment with tooltip (SHA, message, author) |
| `Sparkline` | `points` | No axes; used in tables |
| `ComparisonChart` | `before`, `after`, `deploymentAt` | Continuous line with shaded after-window |
| `ComparisonTable` | `comparison` | Metric, before, after, change %, verdict per metric |
| `DeploymentTimeline` | `deployments` | Vertical list: status icon, short SHA (mono), message (1 line), author avatar, relative time, verdict |
| `IncidentTimeline` | `events` | Grouped by time, icon per event kind, collapsible repeated failures |
| `AnalysisPanel` | `analysis` | "AI" label, summary, possible causes (accordion) with ConfidenceBadge and evidence chips, missing evidence, recommended actions, disclaimer, feedback buttons |
| `EvidenceList` | `items` | Each evidence item with ID chip (e.g. `ev_3`), kind, short description, link |
| `DiffViewer` | `files: {path, hunks}[]`, `mode: 'split' \| 'unified'` | Renders server-provided hunks; line numbers; file tabs; no syntax highlighting in v1.0 |
| `CodeBlock` | `code`, `startLine?` | Mono, line numbers, copy button |
| `DataTable` | `columns`, `rows`, `loading`, `empty`, `pagination` (cursor) | Based on shadcn `Table`; sticky header |
| `EmptyState` | `icon`, `title`, `description`, `action?` | |
| `ErrorState` | `error`, `onRetry?` | Shows message and request ID |
| `ConfirmDialog` | `title`, `description`, `confirmLabel`, `destructive?` | |
| `TypedConfirmDialog` | `expectedText`, ... | Used for PR creation (type repository full name), org/project deletion |
| `CopyButton`, `RelativeTime`, `Mono`, `KeyValueList` | | Small utilities |
| `MonitorForm`, `AssertionEditor`, `HeaderEditor`, `ChannelForm` | | React Hook Form + Zod, server errors mapped to fields via `error.details.fields` |

shadcn/ui primitives used: Button, Input, Textarea, Select, Checkbox, Switch, RadioGroup, Label, Form, Card, Table, Tabs, Badge, Dialog, AlertDialog, Sheet, DropdownMenu, Popover, Tooltip, Separator, Skeleton, Toast (Sonner), Accordion, Command (org switcher search), Avatar, ScrollArea.

## 7. Data fetching conventions

- Query keys: `['org', orgId, 'projects']`, `['project', projectId]`, `['monitor', monitorId, 'metrics', range]`, etc. Defined in `lib/api/queries/*.ts` together with the fetch function and response type.
- Polling: overview, project overview, monitor detail and open incident pages refetch every 30 s (`refetchInterval: 30_000`, paused when the tab is hidden). Async job resources (analysis, suggestion, report, PR) poll every 3 s while status is `queued`/`running`/`generating`/`creating`, then stop.
- Mutations invalidate the narrowest affected keys and show a toast on success. Destructive actions use optimistic updates only where rollback is trivial (pause/resume).
- Errors: `ApiError { status, code, message, details, requestId }`. `401` → redirect to login; `403` → inline "You don't have permission" state; `404` → `not-found`; `429` → toast with retry-after; `5xx` → `ErrorState` with request ID.

## 8. Loading, empty and error states (realistic copy)

| View | Loading | Empty | Error |
|---|---|---|---|
| Overview | Skeleton KPI cards + table rows (5) | "No projects yet. Create a project and add the URL you want to watch." [Create project] | "We couldn't load your overview. Request ID: req_… [Try again]" |
| Monitor checks | Table skeleton | "No checks yet. The first check runs within a minute of creating the monitor." | Inline table error with retry |
| Response chart | Chart-sized skeleton with axis placeholders | "Not enough data for this range yet." | "Chart data unavailable." |
| Deployments | Timeline skeleton | Not connected: "Connect a GitHub repository or send deployments from CI to see them here." [Connect GitHub] [View API example]. Connected but none: "No deployments received yet. Next time you deploy, it will appear here." | Inline error |
| Incidents | List skeleton | "No incidents. All monitors are healthy." (green check icon) | Inline error |
| AI analysis | "Collecting evidence… / Analysing…" step indicator with elapsed time | Not configured: "AI analysis is not configured for this StackWatch instance." Disabled for project: "AI analysis is turned off for this project." [Settings] | "Analysis failed: the AI provider did not respond in time. [Retry]" (limits: "Daily AI limit reached (20/20). Resets at 00:00 UTC.") |
| Code suggestion | "Fetching files at commit `a1b2c3d`… Generating suggestion…" | — | Specific reasons: `forbidden_path`, `snippet_not_found`, `too_large`, with plain-language explanation |
| Integrations | Skeleton cards | "GitHub isn't connected. StackWatch Core only reads deployments and workflow runs — never your code." [Install StackWatch Core] | Inline error |

Loading skeletons must match final layout dimensions to avoid layout shift. Spinners are allowed only inside buttons during mutations.

## 9. Responsive layouts

| Breakpoint | Layout |
|---|---|
| < 640 px | Single column; KPI cards 2 per row; tables become card lists (key fields only); charts full width at 220 px height; DiffViewer forced to `unified` |
| 640–1023 px | Sidebar in Sheet; KPI cards 2–3 per row; tables with horizontal scroll for secondary columns |
| 1024–1439 px | Fixed sidebar; 12-column grid; KPI cards 4 per row; charts 320 px height |
| ≥ 1440 px | Content max-width 1440 px centered; incident detail uses 2 columns (timeline 7/12, analysis 5/12) |

Touch targets ≥ 40 px on mobile. Test viewports: 375×812, 768×1024, 1280×800, 1440×900 (see [13-TESTING](13-TESTING.md) §6).

## 10. Key screen compositions

**Overview:** PageHeader ("Overview", last-updated) → 4 MetricCards (Projects operational x/y, Open incidents, Avg response 24 h, SSL expiring < 30 d) → Projects table (Name, Status, Uptime 30 d, p95 24 h, Sparkline, Last deployment) → two columns: Open incidents list | Recent deployments timeline.

**Incident detail:** Header (title, SeverityBadge, IncidentStatusBadge, opened/duration, project/monitor links, [Acknowledge] [Resolve]) → "Suspected deployment" callout (labelled *correlation*) → left: IncidentTimeline + notes composer; right: AnalysisPanel (+ "Re-run analysis", "Generate code suggestion" when allowed) → Code suggestions list.

**Code suggestion review:** Banner: "Review carefully. StackWatch will only open a draft pull request after you approve. Nothing is merged or deployed automatically." → File list + DiffViewer → Rationale, Risk, Confidence, Test suggestions → PR section: status, CI checks, verification → [Reject] [Create Pull Request] (admin only, disabled with tooltip otherwise).

## 11. Naming and code conventions

- Files and folders: `kebab-case.tsx`; components `PascalCase` exports; hooks `useXxx`; one exported component per file.
- Server Components by default; add `"use client"` only for interactive components (forms, charts, query hooks).
- No `any`; API types from `schema.d.ts`. Props typed with `type XxxProps = {...}`.
- Tailwind: use tokens (`bg-surface`, `text-muted`), never raw hex in components. Compose class names with `cn()`.
- Text: sentence case for headings and buttons ("Create monitor", not "Create Monitor"). Times displayed as relative ("3 min ago") with absolute timestamp in a tooltip.
- Never render raw HTML from the API (`dangerouslySetInnerHTML` is forbidden). AI text is rendered as plain text with a minimal, safe Markdown subset (paragraphs, lists, inline code) via a small in-house renderer that escapes everything else.
- Never store tokens in `localStorage`; never log API responses to the console in production.
