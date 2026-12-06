# 15 — Roadmap

> **Related:** [02-PRD](02-PRD.md) §1 (feature → phase map) · [04-SYSTEM-ARCHITECTURE](04-SYSTEM-ARCHITECTURE.md) · [13-TESTING](13-TESTING.md)

Development is split into phases. **A phase starts only when all phases it depends on are complete** (checklists ticked). Each phase ends with working, tested, deployable software — no phase leaves the main branch broken. Estimates assume 2–3 engineers.

## Overview

```mermaid
flowchart LR
    P0[P0 Foundations] --> P1[P1 Auth & Orgs]
    P1 --> P2[P2 Projects & Dashboard shell]
    P2 --> P3[P3 Monitoring engine]
    P3 --> P4[P4 SSL, Incidents, Notifications]
    P2 --> P5[P5 GitHub Core & Deployments]
    P4 --> P6[P6 Comparison & Regressions]
    P5 --> P6
    P6 --> P7[P7 AI analysis & reports]
    P7 --> P8[P8 Code Access & Suggestions]
    P8 --> P9[P9 Approval PRs & Verification]
    P4 --> P10[P10 Reports, Audit UI, Hardening, Launch]
    P9 --> P10
    P10 --> P11[P11 Post-v1.0]
```

| Phase | Name | Depends on | Features | Est. |
|---|---|---|---|---|
| 0 | Foundations | — | Infra for all | 1 wk |
| 1 | Authentication & organizations | 0 | F-01, F-24, F-25 (backend) | 2 wks |
| 2 | Projects & dashboard shell | 1 | F-02 (shell), projects | 1.5 wks |
| 3 | Monitoring engine | 2 | F-06, F-07, F-08, F-10 | 3 wks |
| 4 | SSL, incidents, notifications | 3 | F-09, F-15, F-22 | 2.5 wks |
| 5 | GitHub Core App & deployments | 2 | F-03, F-04, F-11, F-12 | 2.5 wks |
| 6 | Comparison & regression detection | 4, 5 | F-13, F-14 | 1.5 wks |
| 7 | AI analysis & incident reports | 6 | F-16, F-17 | 2 wks |
| 8 | Code Access App & code suggestions | 7 | F-05, F-18, F-19 | 2.5 wks |
| 9 | Approval-based PRs & fix verification | 8 | F-20, F-21 | 2 wks |
| 10 | Reports, audit UI, hardening, launch | 4, 9 | F-23, F-25 (UI), NFRs | 2.5 wks |
| 11 | Post-v1.0 | 10 | Backlog | — |

Phases 3–4 and 5 can be developed in parallel by different engineers after Phase 2 (they touch different modules: `monitors/checks/incidents/notifications` vs `github/deployments`).

**Milestones:** *Private beta* after Phase 7 (monitoring + deployments + AI explanations, no code access). *v1.0 launch* after Phase 10.

---

## Phase 0 — Foundations
**Goal:** a runnable empty skeleton with CI, conventions and core libraries.

Deliverables:
- Monorepo layout per [14-DEPLOYMENT](14-DEPLOYMENT.md) §1; `apps/api` and `apps/web` scaffolds.
- `docker-compose.yml` (postgres, redis, mailpit, mock-target), `.env.example`, `Makefile`.
- Backend `app/core`: config (with production validation), db session + mixins, errors + handlers, logging with redaction, request ID middleware, `security.py` primitives, `crypto.py`, `pagination.py`, health endpoints, `/meta`.
- `netguard.py` + `http_client.py` with full SSRF test suite (built early because many phases depend on it).
- Celery app with queues and empty beat schedule; first Alembic migration (extensions `pgcrypto`, `citext`).
- Frontend: Tailwind tokens, fonts, shadcn/ui init, `AppShell` placeholder, API client with error mapping, TanStack Query provider, `openapi-typescript` generation script.
- CI workflow `ci.yml` (lint, type check, tests, security scans, image build).

Completion checklist:
- [ ] `docker compose --profile app up` starts all services; `/api/v1/health/ready` returns 200.
- [ ] CI green with lint, mypy, import-linter, pytest, vitest, gitleaks.
- [ ] SSRF unit suite ([13-TESTING](13-TESTING.md) §5.2) passes for `netguard`.
- [ ] Production config validation rejects insecure defaults (tested).
- [ ] `pnpm api:types` generates types from the running API.

## Phase 1 — Authentication & organizations
**Depends on:** 0 · **Goal:** users can sign up, sign in, and work in isolated organizations.

Deliverables:
- Tables: `users`, `user_sessions`, `email_tokens`, `organizations`, `memberships`, `invitations`, `audit_logs`.
- Endpoints §5.2–5.4 of [08-API-DOCUMENTATION](08-API-DOCUMENTATION.md); CSRF; rate limiter; email sending task with templates.
- Authorization dependencies and resource-loader pattern; tenant isolation test harness (route enumeration).
- Audit writer and auth/org audit actions.
- Pages: login, signup, forgot/reset password, verify email, invite acceptance, account profile/security, org settings (general, members).

Completion checklist:
- [ ] AC-01.1–AC-01.4 and AC-24.1–AC-24.2 automated.
- [ ] Isolation suite active and failing for uncovered routes.
- [ ] Cookies have correct flags; CSRF enforced; rate limits tested.
- [ ] E2E-01 (up to onboarding), E2E-02, E2E-09 pass.

## Phase 2 — Projects & dashboard shell
**Depends on:** 1 · **Goal:** the navigable product skeleton with projects.

Deliverables:
- Tables: `projects`, `project_deploy_tokens`. (Columns that reference tables from later phases — `projects.repository_id` and the deployment-source columns — are added by the Phase 5 migration; `incidents.deployment_id` is added by whichever of Phase 4 or Phase 5 is merged second. Every migration only references tables that already exist.)
- Project CRUD, deploy token create/revoke (ingest endpoint comes in Phase 5).
- Full `AppShell` (sidebar, topbar, org switcher, breadcrumbs, mobile sheet), design system components (`StatusBadge`, `MetricCard`, `EmptyState`, `ErrorState`, skeletons, `DataTable`, dialogs).
- Overview page and project overview page with empty states (data widgets show "No data" until Phase 3).
- Onboarding page (project step).

Completion checklist:
- [ ] Project CRUD with role checks; limits (`limit_reached`) tested.
- [ ] All pages have loading/empty/error states; axe checks pass.
- [ ] Responsive layouts verified at 375, 768, 1280, 1440 px.

## Phase 3 — Monitoring engine
**Depends on:** 2 · **Goal:** HTTP and API monitors run on schedule with history and charts.

Deliverables:
- Tables: `monitors`, `check_results` (partitioned) + partition maintenance task, `check_rollups_hourly`.
- Monitor CRUD with encryption of headers/body, test endpoint, pause/resume.
- Dispatcher, `run_check`, assertions, status parser, timings, snippets with redaction, state machine (without incident creation — incidents arrive in Phase 4; state transitions and counters are complete).
- Rollups, metrics endpoint, uptime calculations, retention cleanup.
- UI: monitor form (assertion/header editors, Test button), monitor detail (chart, history table), project overview data, overview KPIs, `UptimeBar`, `ResponseTimeChart`.

Completion checklist:
- [ ] Monitoring engine tests in [13-TESTING](13-TESTING.md) §3.3 (F-06–F-10) pass; critical coverage ≥ 95% for netguard/state.
- [ ] Load script: 1,000 monitors at 60 s — 99% start within 30 s on a dev-sized machine with 2 check workers.
- [ ] Partitions created ahead and dropped after 30 days (tested with clock control).
- [ ] E2E-03 passes.

## Phase 4 — SSL, incidents, notifications
**Depends on:** 3 · **Goal:** users are told when something breaks and can manage incidents.

Deliverables:
- Tables: `ssl_checks`, `incidents`, `incident_events`, `notification_channels`, `notification_deliveries`.
- Incident service (open/dedup/throttle/auto-resolve), wiring from the check state machine; SSL checks and SSL incidents.
- Notification channels (email, Discord), delivery task with retries and throttling, test send, delivery log.
- UI: incidents list and detail (timeline, acknowledge/resolve, notes), SSL card, notification settings.

Completion checklist:
- [ ] AC-09.1, AC-15.1, AC-22.1 automated; F-15/F-22 test list complete.
- [ ] Detection latency (failure → notification) measured < 3 min p95 with 1-min monitors in E2E-04.
- [ ] Notifications contain no secrets (test asserts payloads).

## Phase 5 — GitHub Core App & deployments
**Depends on:** 2 (can run in parallel with 3–4) · **Goal:** deployments flow in from GitHub and CI.

Deliverables:
- Tables: `github_installations`, `repositories`, `github_webhook_deliveries`, `deployments`.
- Install URL + OAuth-verified callback, installation sync, repository listing/connection, deployment source configuration.
- Webhook endpoint (Core) with verification, dedup, async processing of `installation*`, `repository`, `deployment`, `deployment_status`, `workflow_run`.
- Deployment ingest API with deploy tokens; `deployment_failed` incidents (requires Phase 4 incidents — if Phase 4 is not done yet, this item moves to Phase 6).
- `github-stub` service for E2E; recorded payload fixtures.
- UI: integrations page, project repository settings, deployments timeline, deployment markers on charts.

Completion checklist:
- [ ] AC-03.1, AC-03.2, AC-04.1, AC-11.1, AC-11.2 automated.
- [ ] Core App registered for dev and staging with exactly the permissions in [09-GITHUB-INTEGRATION](09-GITHUB-INTEGRATION.md) §3.1.
- [ ] E2E-05 passes.

## Phase 6 — Comparison & regression detection
**Depends on:** 4, 5 · **Goal:** every deployment gets a before/after verdict; regressions open incidents.

Deliverables:
- Table: `deployment_comparisons`; scheduling of early/final evaluations; rules R1–R4; verdict aggregation; regression incidents; suspected-deployment correlation on all incidents; baselines.
- UI: deployment detail comparison page (`ComparisonTable`, `ComparisonChart`), verdict badges in timeline, "suspected deployment" callout on incidents.

Completion checklist:
- [ ] AC-13.1, AC-14.1 automated; rule boundary tests complete.
- [ ] E2E-06 passes.
- [ ] Verified on staging with a real GitHub deployment.

## Phase 7 — AI analysis & incident reports
**Depends on:** 6 · **Goal:** evidence-based AI explanations and downloadable incident reports.

Deliverables:
- Tables: `ai_analyses`, `ai_feedback`.
- Provider interface + `openai_compatible`, `anthropic`, `fake` adapters; evidence builder (without source code); redaction; prompts `rca-1.0`; validation rules; daily limits; auto-trigger on incident open.
- Incident report renderer (Markdown/JSON) and printable incident page.
- UI: `AnalysisPanel`, evidence links, feedback, AI states (not configured, disabled, limit reached, failed).

Completion checklist:
- [ ] AC-16.1, AC-16.2, AC-17.1 automated; injection and redaction tests pass.
- [ ] Golden tests pass with `fake`; nightly real-provider run reviewed manually for 10 sample incidents.
- [ ] E2E-07 passes. **Private beta milestone.**

## Phase 8 — Code Access App & code suggestions
**Depends on:** 7 · **Goal:** optional, separately authorized source-aware analysis and code suggestions.

Deliverables:
- Tables: `code_access_grants`, `code_suggestions`.
- Code Access App registration; second webhook endpoint; `push` handling for `push_to_branch` deployments.
- Grant/revoke flow with disclosure screen; narrowed read tokens; Redis token cache; purge on revocation.
- Evidence extensions (diff summary, patches, source excerpts) with limits and deny-list.
- Suggestion generation (`fix-1.0`), policy checks, diff building, hash.
- UI: source code access settings, "Re-run with source code", suggestion review page with `DiffViewer`.

Completion checklist:
- [ ] AC-05.1, AC-05.2, AC-18.1 automated; policy/diff critical coverage ≥ 95%.
- [ ] Verified that without a grant no Contents API call is made (respx assertion).
- [ ] Code Access App registered with exactly the permissions in [09-GITHUB-INTEGRATION](09-GITHUB-INTEGRATION.md) §3.2 (no Workflows permission).

## Phase 9 — Approval-based PRs & fix verification
**Depends on:** 8 · **Goal:** humans can turn an approved suggestion into a draft PR and see whether it fixed the problem.

Deliverables:
- Table: `pull_request_proposals`.
- Approval endpoint with all preconditions; `create_pull_request` task (idempotent steps, base-change detection, draft PR, PR body template); audit and timeline entries.
- `pull_request`, `check_suite`, `check_run`, `status` webhook handling; verification evaluation.
- UI: typed confirmation dialog, PR status, CI checks, verification status.

Completion checklist:
- [ ] AC-20.1, AC-20.2, AC-21.1 automated; test asserts no merge endpoint is ever called.
- [ ] E2E-08 passes.
- [ ] Staging manual check: draft PR on new branch only; default branch untouched.

## Phase 10 — Reports, audit UI, hardening, launch
**Depends on:** 4, 9 · **Goal:** production-ready v1.0.

Deliverables:
- Table: `reports`; report generation/download; printable report page; CSV safety.
- Audit log UI with filters.
- Security hardening: CSP with nonces, firewall script, container hardening, Schemathesis clean, dependency audit clean.
- Production compose, Caddy, deploy workflow with approvals, backups configured, restore drill, runbook, external uptime monitoring of StackWatch.
- Public docs pages: getting started, GitHub permissions explained, deploy-token CI example, outbound IPs, security/disclosure.

Completion checklist:
- [ ] AC-23.1, AC-25.1 automated; E2E-10, E2E-11, E2E-12 pass.
- [ ] Release acceptance checklist ([13-TESTING](13-TESTING.md) §8) fully ticked on staging.
- [ ] NFR-01 (API p95), NFR-02 (LCP), NFR-11 (a11y) measured and recorded.
- [ ] Requirement traceability script reports no uncovered acceptance criteria.
- [ ] **v1.0 launch.**

## Phase 11 — Post-v1.0 backlog (prioritized)
1. TOTP two-factor authentication and recovery codes.
2. PostgreSQL Row-Level Security as defense in depth.
3. Public status pages per project.
4. Slack and generic webhook notification channels.
5. Error-event ingestion API (stack traces) as additional AI evidence.
6. Multi-region check workers with per-region results.
7. Maintenance windows (excluded from uptime and alerts).
8. Per-project regression thresholds.
9. Server-side PDF reports.
10. Dark theme.
11. Billing and plans.

Each backlog item requires a PRD update and documentation changes before implementation.
