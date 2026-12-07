# 02 — Product Requirements Document (PRD)

> **Scope:** StackWatch v1.0
> **Related:** [01-PROJECT-OVERVIEW](01-PROJECT-OVERVIEW.md) · [08-API-DOCUMENTATION](08-API-DOCUMENTATION.md) · [13-TESTING](13-TESTING.md) · [15-ROADMAP](15-ROADMAP.md)

Every feature has an ID (`F-xx`). Requirements use the IDs `FR-xx.y` (functional) and `NFR-xx` (non-functional). Tests reference these IDs (see [13-TESTING](13-TESTING.md) §9). The keywords **must**, **should** and **may** follow RFC 2119.

---

## 1. Feature list and roadmap phase

| ID | Feature | Phase | Priority |
|---|---|---|---|
| F-01 | User authentication and account management | 1 | Must |
| F-02 | Professional SaaS dashboard | 2 | Must |
| F-03 | GitHub App integration (Core App) | 5 | Must |
| F-04 | Repository selection and connection | 5 | Must |
| F-05 | Optional authorized source-code analysis (Code Access App) | 8 | Must |
| F-06 | Website uptime monitoring | 3 | Must |
| F-07 | API endpoint monitoring | 3 | Must |
| F-08 | HTTP status and response-time tracking | 3 | Must |
| F-09 | SSL certificate expiry monitoring | 4 | Must |
| F-10 | Background scheduled monitoring | 3 | Must |
| F-11 | GitHub deployment event integration | 5 | Must |
| F-12 | Deployment and commit history | 5 | Must |
| F-13 | Before-and-after deployment comparison | 6 | Must |
| F-14 | Performance regression detection | 6 | Must |
| F-15 | Error and incident management | 4 | Must |
| F-16 | AI-powered root-cause suggestions | 7 | Must |
| F-17 | AI-generated incident reports | 7 | Must |
| F-18 | Code-level improvement suggestions | 8 | Must |
| F-19 | Original versus suggested code comparison | 8 | Must |
| F-20 | Optional GitHub Pull Request creation after explicit approval | 9 | Must |
| F-21 | Automated tests and fix verification | 9 (product), 0+ (platform tests) | Must |
| F-22 | Email and Discord notifications | 4 | Must |
| F-23 | Monitoring history and downloadable reports | 10 | Must |
| F-24 | Organizations, members and roles | 1 | Must (supports F-01 and data isolation) |
| F-25 | Audit log | 1 (backend), 10 (UI) | Must (security rule) |
| F-26 | Public status pages per project | 11 | Post-v1.0 |
| F-27 | Error-event ingestion API (stack traces for AI) | 11 | Post-v1.0 |
| F-28 | Maintenance windows (excluded from uptime and alerts) | 11 | Post-v1.0 |
| F-29 | Per-project regression thresholds | 11 | Post-v1.0 |
| F-30 | Server-side PDF reports | 11 | Post-v1.0 |
| F-31 | Dark theme | 11 | Post-v1.0 |
| F-32 | Billing and plans | 11 | Post-v1.0 |
| F-33 | Website route discovery & bulk monitor creation | 11 | Post-v1.0 |

## 2. Roles and permissions

| Capability | owner | admin | member | viewer |
|---|:-:|:-:|:-:|:-:|
| View projects, monitors, deployments, incidents, analyses | ✅ | ✅ | ✅ | ✅ |
| Create/edit/pause/delete monitors and projects | ✅ | ✅ | ✅ | ❌ |
| Acknowledge/resolve incidents, add notes | ✅ | ✅ | ✅ | ❌ |
| Trigger AI analysis, rate analysis | ✅ | ✅ | ✅ | ❌ |
| Generate code suggestions (needs code access grant) | ✅ | ✅ | ✅ | ❌ |
| **Approve a code suggestion and create a Pull Request** | ✅ | ✅ | ❌ | ❌ |
| Install/remove GitHub Apps, connect repositories | ✅ | ✅ | ❌ | ❌ |
| Grant/revoke source-code access | ✅ | ✅ | ❌ | ❌ |
| Manage notification channels | ✅ | ✅ | ❌ | ❌ |
| Rotate project deploy tokens | ✅ | ✅ | ❌ | ❌ |
| Invite/remove members, change roles | ✅ | ✅ (not owners) | ❌ | ❌ |
| View audit log | ✅ | ✅ | ❌ | ❌ |
| Rename/delete organization, transfer ownership | ✅ | ❌ | ❌ | ❌ |
| Generate/download reports | ✅ | ✅ | ✅ | ✅ |

The backend is the single source of truth for these permissions (see [06-BACKEND-GUIDE](06-BACKEND-GUIDE.md) §6). The frontend only hides controls for convenience.

## 3. User journeys

### J-1: First-time setup (Priya, solo developer)
1. Priya signs up with email and password, receives a verification email and clicks the link.
2. She lands on **Onboarding**: "Create your first project". She enters name `Shop` and production URL `https://shop.example.com`.
3. StackWatch proposes an HTTP monitor for the URL (1-minute interval). She clicks **Create monitor**; the first check runs within 60 seconds and the page shows a live status.
4. She clicks **Connect GitHub**, installs the StackWatch Core App on one repository and returns. She selects the repository for the project and chooses the deployment source (`GitHub Deployments`).
5. She adds a Discord webhook as a notification channel and sends a test message.
6. The dashboard shows the project as **Operational** with an uptime bar and a response-time chart.

### J-2: Detecting a regression after a deployment (Marcus, engineering lead)
1. A merge to `main` triggers the team's deploy workflow; GitHub sends `deployment` and `deployment_status` events.
2. StackWatch records the deployment with commit SHA, message, author and time; a deployment marker appears on charts.
3. 15 minutes later, an early comparison runs; 60 minutes later, the final comparison runs. p95 latency rose from 210 ms to 640 ms.
4. StackWatch opens a `performance_regression` incident (severity `major`), links it to the deployment and notifies Discord.
5. AI analysis runs automatically and suggests, with medium confidence, that the regression correlates with the deployment, cites the comparison numbers, and lists missing evidence: "no source access; enable code access to inspect the changed files".

### J-3: Analysing with source access and approving a Pull Request (Marcus)
1. Marcus (admin) installs the StackWatch Code Access App on the repository and, in **Project → Settings → Source code access**, grants `read_write` access after reading what it allows.
2. On the incident, he clicks **Re-run analysis with source code**. The evidence bundle now includes the files changed in the deployment (limited and redacted).
3. The analysis proposes a possible cause: an N+1 query introduced in `orders/service.py`. He clicks **Generate code suggestion**.
4. The suggestion page shows original vs suggested code side by side, the rationale, risks and test suggestions.
5. He clicks **Create Pull Request**, reads the confirmation dialog ("StackWatch will create branch `stackwatch/suggestion-3f9a1c2b` and open a **draft** Pull Request. Nothing will be merged or deployed."), types the repository name to confirm, and approves.
6. The draft PR appears in GitHub. StackWatch shows CI check results from GitHub Actions. After the team merges and deploys, StackWatch compares health for 60 minutes and marks the fix **Verified**.

### J-4: Downtime at night (Sam, on-call)
1. The API monitor for `https://api.example.com/health` fails twice in a row (timeout).
2. An incident `monitor_down` (severity `critical`) opens; email and Discord notifications are sent.
3. Sam opens the incident from the email link: the timeline shows failed checks with error kind `timeout`, the last deployment 12 minutes earlier and the AI summary.
4. Sam acknowledges the incident. When checks succeed twice in a row, the incident auto-resolves and a "resolved" notification is sent.
5. The next morning Sam downloads the AI incident report as Markdown and pastes it into the team's postmortem.

### J-5: Monthly client report (Elena, agency)
1. Elena opens **Reports**, picks project `Client A`, range "last month", type "uptime".
2. She downloads the CSV and opens the printable report, saving it as PDF from the browser.

## 4. Functional requirements and acceptance criteria

### F-01 Authentication and account management
**Functional requirements**
- FR-01.1 Users must sign up with email, password and full name. Passwords: 10–128 characters, checked against a list of common passwords.
- FR-01.2 A verification email must be sent; unverified users can sign in but cannot create monitors or install integrations until verified.
- FR-01.3 Login creates a server-side session stored in an HTTP-only, Secure, SameSite=Lax cookie. Idle timeout 7 days, absolute lifetime 30 days.
- FR-01.4 Users can log out (current session), list active sessions and revoke any of them.
- FR-01.5 Password reset via a single-use emailed token valid for 30 minutes; all sessions are revoked after a reset.
- FR-01.6 Users can change name and password (password change requires the current password).
- FR-01.7 Users can delete their account. If they are the sole owner of an organization with other members, they must transfer ownership first.
- FR-01.8 Login, signup and reset endpoints are rate limited (see [12-SECURITY](12-SECURITY.md) §7).
- FR-01.9 Login failures and password-reset requests must not reveal whether an email is registered (generic messages). Signup returns `409 email_taken` for an existing email; this accepted risk is mitigated by signup rate limits (see [12-SECURITY](12-SECURITY.md) §2).
- FR-01.10 (Phase 11.1) Users may enable optional RFC 6238 TOTP two-factor authentication using an authenticator app; enabling 2FA requires password confirmation plus a valid 6-digit TOTP code, generates 8 single-use hashed recovery codes shown once, and revokes other active sessions. Disabling or regenerating recovery codes requires password confirmation plus a valid TOTP or recovery code. When 2FA is enabled, login issues a short-lived single-use 2FA challenge token rather than a session cookie until verified.

**Acceptance criteria**
- AC-01.1 Given a new email, when I sign up, then I am signed in, a personal organization named "<Full name>'s workspace" exists with me as `owner`, and a verification email is queued.
- AC-01.2 Given 6 failed logins in 1 minute from one IP, then the 6th returns `429` with code `rate_limited`.
- AC-01.3 Given a reset token used once, when it is used again, then the response is `400 invalid_token`.
- AC-01.4 Given I revoke a session, then requests with that cookie return `401 unauthenticated`.
- AC-01.5 Given TOTP 2FA is enabled on an account, when logging in with valid password, then a 2FA challenge is returned without setting session cookies until verified by a valid TOTP code or unused recovery code.

### F-24 Organizations, members and roles
- FR-24.1 Users can create additional organizations and switch between them.
- FR-24.2 Owners/admins can invite by email with a role; invitations expire after 7 days.
- FR-24.3 Owners/admins can change roles and remove members; admins cannot modify owners. There must always be at least one owner.
- FR-24.4 Every resource belongs to exactly one organization; members of other organizations can never read or modify it.
- FR-24.5 PostgreSQL Row-Level Security (`stackwatch_app`, transaction-scoped GUC context `app.current_org_id` / `app.current_user_id`) enforces tenant isolation at the database layer as defense in depth.
- AC-24.1 Given user A in org X and user B only in org Y, when B requests any org X resource by ID, then the response is `404 not_found` (not `403`, to avoid confirming existence).
- AC-24.2 Given an invitation accepted by a user whose email differs from the invited email, then acceptance fails with `400 invitation_email_mismatch`.
- AC-24.3 Given a database query executed as `stackwatch_app` without matching tenant GUC context (or targeting a foreign `organization_id`), PostgreSQL RLS returns 0 rows on reads and rejects cross-tenant writes.

### F-02 Dashboard
- FR-02.1 The organization overview shows: count of projects by status, open incidents, monitors down, upcoming SSL expiries (< 30 days), recent deployments (last 10) and 24-hour response-time sparkline per project.
- FR-02.2 Each project page shows status, uptime for 24 h / 7 d / 30 d, a 90-day uptime bar, a response-time chart with deployment markers, monitors, recent deployments and open incidents.
- FR-02.3 Every list has realistic empty, loading and error states (see [05-FRONTEND-GUIDE](05-FRONTEND-GUIDE.md) §8).
- FR-02.4 Status data refreshes automatically every 30 seconds on overview and project pages.
- AC-02.1 Given an organization with no projects, the dashboard shows an empty state with a "Create project" action.
- AC-02.2 Given a monitor that is down, then the project status shows "Down" in red with a text label (not color only).

### F-03 GitHub App integration (Core App)
- FR-03.1 Owners/admins can install the Core App from StackWatch. The installation is linked to the StackWatch organization only after verifying, via GitHub user authorization, that the installing user can access that installation.
- FR-03.2 Core App permissions are read-only: Metadata, Deployments, Actions, Commit statuses, Checks (see [09-GITHUB-INTEGRATION](09-GITHUB-INTEGRATION.md) §3).
- FR-03.3 Installation events (`installation`, `installation_repositories`) keep the repository list in sync, including suspension and uninstallation.
- FR-03.4 A GitHub installation can be linked to only one StackWatch organization.
- AC-03.1 Given a forged setup callback with an `installation_id` the user cannot access, then linking fails with `403 installation_not_accessible` and an audit entry is written.
- AC-03.2 Given the app is uninstalled on GitHub, then within 1 minute of the webhook the installation shows "Removed" and deployment ingestion for its repositories stops.

### F-04 Repository selection and connection
- FR-04.1 A project can be connected to at most one repository from an installation of its organization; a repository can be connected to multiple projects (e.g. staging and production).
- FR-04.2 The user chooses the deployment source: `github_deployments`, `workflow_runs` (with workflow name), `push_to_branch` (with branch) or `api_only`.
- FR-04.3 Disconnecting a repository keeps historical deployments.
- AC-04.1 Given repository list from installation 123, when I connect repository 456 that is not in my organization's installations, then `404 not_found`.

### F-05 Optional authorized source-code analysis
- FR-05.1 Source access requires both (a) the Code Access App installed on the repository and (b) an explicit in-app grant per project by an owner/admin with scope `read` or `read_write`.
- FR-05.2 The grant screen must explain what is read, what is sent to the AI provider, retention and how to revoke.
- FR-05.3 Revoking a grant takes effect immediately for new analyses and suggestions; existing file snippets stored in analyses are deleted within 24 hours.
- FR-05.4 Only files referenced by evidence (changed files in the deployment diff, paths in error responses) are fetched, with limits: max 20 files, max 100 KB per file, max 300 KB total.
- FR-05.5 Files matching the sensitive-path deny list (e.g. `.env*`, `*.pem`, `*.key`, `secrets/**`) are never fetched.
- AC-05.1 Given no grant, when I request a code suggestion, then `403 code_access_required`.
- AC-05.2 Given a `read` grant, when I try to create a PR, then `403 code_access_write_required`.

### F-06 Website uptime monitoring / F-07 API endpoint monitoring / F-08 Status and response time
- FR-06.1 A monitor has: name, type (`http` | `api`), URL, interval (60, 300, 900, 1800, 3600 s), timeout (1,000–30,000 ms, default 10,000), failure threshold (1–5, default 2), recovery threshold (1–5, default 2), expected status codes (default `200-399` for `http`, `200-299` for `api`), optional latency threshold in ms.
- FR-07.1 API monitors additionally support method (`GET`, `HEAD`, `POST`, `PUT`, `PATCH`, `OPTIONS`), up to 20 custom headers (values encrypted at rest and masked in UI), a request body up to 10 KB, and assertions: `body_contains`, `body_not_contains`, `json_path_equals`, `json_path_exists`, `header_equals`, `response_time_below`.
- FR-08.1 Each check records status code, total response time and phases (DNS, connect, TLS, time-to-first-byte), response size, resolved IP, error kind and, on failure, a redacted response snippet (max 2 KB).
- FR-06.2 Users can run a one-off **Test** of a monitor configuration before saving (rate limited to 10 per minute per user).
- FR-06.3 URLs must pass SSRF validation at save time and at every check (see [12-SECURITY](12-SECURITY.md) §5).
- FR-06.4 Default limit: 50 monitors per organization (configurable per org by operators).
- FR-06.5 Monitors support selecting 1–5 probe worker regions (`us-east`, `us-west`, `eu-west`, `ap-south`, `ap-northeast`; default `us-east`), recording `region` per `CheckResult`, filtering check history/metrics by region, and querying per-region summaries (`GET /monitors/{monitor_id}/regions`).
- AC-06.1 Given URL `http://169.254.169.254/latest/meta-data`, when I save, then `422 blocked_target`.
- AC-06.2 Given a monitor with interval 60 s, then consecutive successful checks are on average 60 s ± 10 s apart.
- AC-06.3 Given a monitor configured with `["us-east", "eu-west"]`, `dispatch_due_checks` schedules one task per region, regional executions record distinct `CheckResult.region` values, and `GET /monitors/{monitor_id}/regions` + `?region=` filtering isolate per-region results cleanly.
- AC-07.1 Given assertion `json_path_equals $.status == "ok"` and response `{"status":"degraded"}`, then the check fails with error kind `assertion_failed` and the failing assertion is shown.

### F-09 SSL certificate monitoring
- FR-09.1 For `https` monitors with SSL checking enabled (default on), the certificate is checked every 12 hours and after every monitor URL change.
- FR-09.2 Recorded: issuer, subject, SANs, serial, validity dates, days remaining, chain validity and validation error.
- FR-09.3 Notifications at 30, 14, 7, 3 and 1 days remaining (once per threshold per certificate).
- FR-09.4 An `ssl_expiring` incident (major) opens at < 7 days; an `ssl_invalid` incident (critical) opens if expired or invalid.
- AC-09.1 Given a certificate expiring in 13 days that was already notified at 14 days, then no new notification is sent until 7 days.

### F-10 Background scheduled monitoring
- FR-10.1 Checks run in Celery workers, dispatched by a scheduler every 15 seconds based on each monitor's `next_check_at`.
- FR-10.2 A failed check triggers a confirmation re-check after 20 seconds when the failure threshold has not been reached yet.
- FR-10.3 Paused monitors are never checked; deleted monitors stop within one dispatch cycle.
- FR-10.4 A single slow target must not delay other checks (hard timeouts, bounded concurrency).
- AC-10.1 Given 1,000 active 1-minute monitors in a load test, then 99% of checks start within 30 s of their scheduled time.

### F-11 Deployment events / F-12 Deployment and commit history
- FR-11.1 StackWatch ingests deployments from: GitHub `deployment` + `deployment_status` events, `workflow_run` completed events (for a configured workflow name), `push` events to a configured branch (Code Access App only, because push events require Contents permission — otherwise use workflow runs) and the deployment ingest API with a project deploy token.
- FR-11.2 Webhooks are verified (HMAC SHA-256) and de-duplicated by delivery ID.
- FR-11.3 Deployments store: source, external ID, environment, status, commit SHA, commit message and author (when available), ref, URL, start and finish times.
- FR-12.1 The deployment list shows newest first with status, commit, author, environment, duration and comparison verdict.
- FR-12.2 Deployment markers appear on every response-time chart of the project.
- AC-11.1 Given the same webhook delivery is received twice, then only one deployment exists.
- AC-11.2 Given an invalid signature, then `401 invalid_signature`, nothing is stored except a security log line.

### F-13 Before/after comparison / F-14 Regression detection
- FR-13.1 For each successful deployment and each active monitor of the project, StackWatch computes comparisons at T+15 min (`early`) and T+60 min (`final`), where T is the deployment finish time.
- FR-13.2 Metrics: sample count, uptime %, error rate, average, p50, p95, p99 response time, status-code distribution.
- FR-13.3 The "before" window is the 24 hours before T; the "after" window is T → T+60 min (`final`) or T → T+15 min (`early`).
- FR-14.1 Regression rules (exact thresholds in [10-MONITORING-ENGINE](10-MONITORING-ENGINE.md) §9) produce verdicts `improved`, `unchanged`, `regressed` or `insufficient_data`.
- FR-14.2 A `regressed` final verdict opens a `performance_regression` incident linked to the deployment (one incident per deployment, listing all regressed monitors).
- AC-13.1 Given fewer than the minimum samples (before < 20, or after < 20 for `final` / < 10 for `early`; see [10-MONITORING-ENGINE](10-MONITORING-ENGINE.md) §9.3), then verdict is `insufficient_data` and no incident is opened.
- AC-14.1 Given before p95 = 200 ms and after p95 = 400 ms with 60 samples each, then verdict `regressed`.

### F-15 Incident management
- FR-15.1 Incident types: `monitor_down`, `performance_regression`, `ssl_expiring`, `ssl_invalid`, `deployment_failed`.
- FR-15.2 Statuses: `open` → `acknowledged` → `resolved` (resolve is allowed from `open` too). Severities: `critical`, `major`, `minor`.
- FR-15.3 Only one unresolved incident may exist per deduplication key (e.g. `monitor_down:<monitor_id>`).
- FR-15.4 `monitor_down` auto-resolves after the recovery threshold. Other types are resolved manually or when the condition clears (SSL renewed).
- FR-15.5 Each incident has a timeline of events (opened, check failures, notifications, acknowledgement, notes, analyses, PR events, resolution).
- FR-15.6 The incident links the most recent successful deployment of the project within 24 h before it opened ("suspected deployment"), clearly labelled as a correlation, not a cause.
- AC-15.1 Given an open `monitor_down` incident, when more failures occur, then no second incident is opened and failures are appended to the timeline (max one timeline entry per 5 minutes, with counts).

### F-16 AI root-cause suggestions
- FR-16.1 An analysis runs automatically when an incident opens (if AI is enabled for the project and the org's daily limit is not reached) and on manual request.
- FR-16.2 The AI receives only the evidence bundle (see [11-AI-ENGINE](11-AI-ENGINE.md) §3). Secrets are redacted before sending.
- FR-16.3 Output must validate against the structured schema; every hypothesis must cite at least one existing evidence ID; confidence is `low`, `medium` or `high` with server-side rules limiting `high`.
- FR-16.4 The UI shows "Possible causes", confidence badges, cited evidence (clickable), missing evidence and a disclaimer.
- FR-16.5 Users can rate an analysis helpful/not helpful with an optional comment.
- FR-16.6 Default limit: 20 analyses per organization per day.
- AC-16.1 Given the LLM returns a hypothesis citing evidence `ev_99` that does not exist, then that hypothesis is dropped and the analysis records a validation warning.
- AC-16.2 Given no LLM provider is configured, then AI sections show "AI analysis is not configured" and all other features work.

### F-17 AI incident reports
- FR-17.1 For any incident with a completed analysis, users can download a Markdown report (summary, impact, timeline, possible causes with confidence, evidence, actions taken, follow-ups) and view it on a printable page.
- FR-17.2 Reports are generated from stored data and the latest analysis; the timeline section is generated deterministically by the server, not by the LLM.
- AC-17.1 Given a resolved incident, the report contains the exact open and resolve timestamps from the database.

### F-18 Code suggestions / F-19 Original vs suggested comparison
- FR-18.1 Requires an active code access grant. Generated from a completed analysis and one selected hypothesis.
- FR-18.2 The AI returns snippet-level replacements; the server applies them to files fetched at a pinned commit SHA, rejects suggestions whose original snippet is not found exactly once, and produces a unified diff.
- FR-18.3 Limits: max 5 files, max 300 changed lines. Paths under `.github/workflows/`, lockfiles and deny-listed sensitive paths cannot be changed.
- FR-19.1 The review page shows side-by-side and unified views, file list, line numbers, rationale, risk level, confidence and test suggestions.
- AC-18.1 Given the AI proposes a change to `.github/workflows/deploy.yml`, then the suggestion is rejected with `failed` status and reason `forbidden_path`.

### F-20 Approval-based Pull Request creation
- FR-20.1 Only owners/admins with a `read_write` grant can create a PR.
- FR-20.2 Approval requires a confirmation dialog in which the user types the repository full name; the request includes the SHA-256 of the diff shown, and the server rejects the request if it differs from the stored diff (`409 diff_changed`).
- FR-20.3 The server creates a new branch `stackwatch/suggestion-<first 8 chars of suggestion id>` from the default branch head, commits the change and opens a **draft** PR. It must fail (`409 base_changed`) if the target files changed since the suggestion's base SHA.
- FR-20.4 StackWatch never merges, never pushes to existing branches and never triggers deployments.
- FR-20.5 Every approval and PR creation is written to the audit log and the incident timeline.
- AC-20.1 Given a `member` role, when POST `/code-suggestions/{id}/pull-request`, then `403 forbidden`.
- AC-20.2 Given a successful creation, then exactly one PR exists and repeating the request returns the existing PR (`200`, idempotent).

### F-21 Automated tests and fix verification
- FR-21.1 After PR creation, StackWatch shows the PR's check runs (GitHub Actions) status: `pending`, `success`, `failure`, `none`.
- FR-21.2 When the PR is merged and a deployment containing the merge commit succeeds, StackWatch evaluates the incident's monitors for 60 minutes and sets verification `verified` (no failures and p95 within 1.2× the pre-incident baseline), `not_verified` or `inconclusive` (insufficient data).
- FR-21.3 StackWatch itself never executes user code or tests.
- FR-21.4 Platform quality: every feature ships with automated tests as specified in [13-TESTING](13-TESTING.md).
- AC-21.1 Given the PR is closed without merge, then verification is `inconclusive` with reason `pr_closed`.

### F-22 Notifications
- FR-22.1 Channels: `email` (1–10 recipients; recipients who are not members of the organization must confirm an opt-in email before they receive notifications, so StackWatch cannot be used to send mail to arbitrary addresses), `discord` (webhook URL; only `https://discord.com/api/webhooks/...` or `https://discordapp.com/api/webhooks/...`), `slack` (incoming webhook URL `https://hooks.slack.com/services/...`), and `webhook` (generic SSRF-guarded HTTPS webhook with optional HMAC-SHA256 signing header `X-StackWatch-Signature`).
- FR-22.2 Events: `incident.opened`, `incident.acknowledged`, `incident.resolved`, `regression.detected`, `ssl.expiring`, `analysis.completed`, `pull_request.created`, `verification.completed`.
- FR-22.3 Channels can be scoped to all projects or selected projects and to selected events.
- FR-22.4 Delivery retries 3 times with exponential backoff; failures are visible in the delivery log.
- FR-22.5 Throttling: max 1 notification per incident per channel per 15 minutes, except `opened` and `resolved`.
- FR-22.6 Notifications never contain secrets, headers or response bodies; they contain titles, statuses, timestamps and links.
- AC-22.1 Given a test message request, then a message is delivered and recorded with status `sent` or `failed` with the error.
- AC-22.2 Given a `slack` or `webhook` channel, invalid or private SSRF target URLs fail validation with `422 validation_error`, and valid deliveries emit Slack payloads or signed HMAC-SHA256 webhook JSON requests recorded in `notification_deliveries`.

### F-23 Monitoring history and reports
- FR-23.1 Check history is browsable per monitor with filters (time range, success/failure) and cursor pagination.
- FR-23.2 Raw check results are retained 30 days; hourly rollups 13 months; incidents, deployments and analyses for the life of the project.
- FR-23.3 Report types: `uptime` (per monitor, per day), `incidents`, `deployments`; formats `csv`, `json`, and `pdf` (server-side generated); max range 366 days; generated asynchronously; downloadable for 7 days.
- FR-23.4 A printable report page (`/print/...`) renders charts and tables for browser "Save as PDF".
- AC-23.1 Given a report request for 400 days, then `422 validation_error`.

### F-25 Audit log
- FR-25.1 Security-relevant actions are recorded (list in [12-SECURITY](12-SECURITY.md) §9) with actor, action, target, IP, user agent, request ID and time.
- FR-25.2 Owners/admins can view and filter the audit log; entries cannot be edited or deleted via the API.
- AC-25.1 Given a PR creation, then an audit entry `pull_request.created` exists with the suggestion ID and diff hash.

### F-26 Public status pages per project (Phase 11.3)
- FR-26.1 Project owners/admins can enable or disable a public read-only status page for a project (`/status/{slug}`), customize its unique `public_status_slug`, `public_status_title`, and `public_status_description`, and inspect audit log entries (`project.public_status_updated`) on toggle.
- FR-26.2 Public status pages expose only sanitized service health (`status`, monitor display names/states, 24 h / 7 d / 30 d uptime percentages, 90-day uptime bars, and recent incident titles/severities/timestamps over the past 14 days). Target monitor URLs, request headers, assertions, internal notes, repository names, and AI analyses are never exposed.
- AC-26.1 Given a project with `public_status_enabled = true` and slug `my-service`, when an unauthenticated request hits `GET /api/v1/public/status/my-service`, then `200` returns sanitized status, monitors, 90-day uptime bars, and recent incidents without leaking private URLs or headers; when disabled or unknown, then `404 not_found`.

### F-27 Error-event ingestion API (Phase 11.5)
- FR-27.1 Applications can ingest redacted exception & stack-trace events to `POST /api/v1/ingest/error-events` using a project deploy token (`Authorization: Bearer swd_...`), scoped strictly to that project's organization with PostgreSQL RLS isolation.
- FR-27.2 Secret tokens, credentials, and PII in error messages, stack traces, frames, tags, and request paths are redacted before persistence, and recent project error events are automatically included in AI incident analysis evidence bundles (`error_events` kind) and source-file relevance ranking.
- AC-27.1 Given an ingested error event carrying a secret token and stack frames, `POST /api/v1/ingest/error-events` returns `201` with redacted fields persisted, `GET /api/v1/projects/{project_id}/error-events` isolates tenants (`404` cross-org), and `build_evidence_bundle` includes the `error_events` item in AI evidence.

### F-28 Maintenance windows (Phase 11.7)
- FR-28.1 Project members/admins can schedule start/end maintenance windows (`starts_at` < `ends_at`) scoped to all monitors or selected monitors in a project (`GET/POST/DELETE /projects/{project_id}/maintenance-windows`).
- FR-28.2 Monitor checks executing during an active maintenance window record `CheckResult.in_maintenance = true`, never open or escalate incidents or dispatch alert notifications, and are excluded from uptime percentages, hourly rollups, and uptime reports.
- AC-28.1 Given an active maintenance window covering a monitor whose target returns HTTP 500, running checks records `in_maintenance = true` without creating an incident or sending alerts, and `GET /projects/{project_id}/summary` / `GET /monitors/{monitor_id}/metrics` exclude those samples from uptime calculation.

### F-29 Per-project regression thresholds (Phase 11.8)
- FR-29.1 Organization admins/owners can customize or reset a project's deployment regression thresholds via `PATCH /projects/{project_id}` (`regression_thresholds`: `error_rate_delta`, `error_rate_min_failed_checks`, `p95_ratio`, `p95_min_diff_ms`, `p50_ratio`, `p50_min_diff_ms`, `new_5xx_after_min_share`, `min_before_samples`, `min_after_samples_early`, `min_after_samples_final`), recording an audit entry `project.regression_thresholds_updated`. Passing `regression_thresholds: null` resets to platform defaults.
- FR-29.2 `evaluate_deployment` evaluates before/after deployment windows using the project's resolved thresholds (falling back to platform defaults when unset), overriding R1–R4 and minimum sample gates per project.
- AC-29.1 Given custom per-project thresholds tightened on `p95_ratio` and `p95_min_diff_ms`, when a deployment has latency degradation below platform defaults (`1.30x / 100 ms`) but above the project's custom thresholds, `evaluate_deployment` records `REGRESSED` and opens a `performance_regression` incident; non-admin updates fail with `403 forbidden`, and `regression_thresholds: null` restores defaults.

### F-30 Server-side PDF reports (Phase 11.9)
- FR-30.1 Asynchronous reports support `format: "pdf"` (`POST /projects/{project_id}/reports`), rendered server-side into valid paginated `application/pdf` binaries containing report metadata, KPI summary, and tabular rows, and downloadable via `GET /reports/{report_id}/download` with `Content-Type: application/pdf`.
- AC-30.1 Given a queued report with `type: "uptime"` and `format: "pdf"`, running report generation produces `status = completed`, `content_type = application/pdf`, valid `%PDF-1.4` bytes with title/summary/rows, and `GET /api/v1/reports/{id}/download` streams `200 application/pdf` with `X-Content-Type-Options: nosniff`.

### F-31 Dark theme (Phase 11.10)
- FR-31.1 Users can select `system`, `light`, or `dark` color themes via the workspace Topbar toggle or Account Profile appearance settings, backed by semantic CSS custom properties (`:root` and `:root.dark` in `globals.css`) with `--primary-foreground` contrast tokens and print-mode light overrides.
- FR-31.2 Theme preference persists in `localStorage` (`stackwatch-theme`) and applies before hydration via a CSP-nonced bootstrap script without flash of unstyled content.
- AC-31.1 Selecting `dark`, `light`, or `system` updates `document.documentElement`'s `dark` class and persists the choice in `localStorage`, while the pre-hydration bootstrap script applies the stored theme without violating script CSP.

### F-32 Billing and plans (Phase 11.11)
- FR-32.1 Every organization belongs to a plan tier (`free`, `pro`, or `team`) with defined monthly pricing and resource quotas (`members_per_organization`, `projects_per_organization`, `monitors_per_organization`, `min_check_interval_seconds`, `notification_channels_per_organization`, `ai_analyses_per_day`, `code_suggestions_per_day`, `reports_per_day`), enforced uniformly across service quota checks.
- FR-32.2 Organization members can inspect current plan, billing status, live quota usage, and plan catalog via `GET /organizations/{org_id}/billing`, and organization owners can switch tiers and set billing email via `PUT /organizations/{org_id}/billing/plan` (audited as `organization.plan_updated`), with signed Stripe webhook lifecycle handling (`POST /billing/stripe/webhook`).
- AC-32.1 Given an organization on the `free` plan (or constrained `org.limits`), `GET /organizations/{org_id}/billing` returns current usage/limits and plan catalog, non-owners receive `403 forbidden` on `PUT /organizations/{org_id}/billing/plan`, owners can upgrade to `pro` updating `plan_tier` and `limits` (lifting quota limits cleanly), and invalid Stripe webhook signatures return `401 invalid_signature`.

### F-33 Website route discovery and bulk monitor setup (Phase 11.12)
- FR-33.1 Project members with verified emails can scan a public root website URL (`POST /projects/{project_id}/monitors/discover`) using SSRF-guarded outbound fetches (`resolve_and_check` + pinned-IP transport with redirect revalidation and capped response size) to extract same-origin HTML anchor links and `/sitemap.xml` routes, flagging URLs already monitored in the project.
- FR-33.2 Project members with verified emails can create multiple monitors in one request (`POST /projects/{project_id}/monitors/bulk`) sharing interval, expected status, threshold, and region defaults, validating every target URL against SSRF rules (`422 blocked_target`), skipping duplicate project URLs when `skip_duplicates=true`, and enforcing organization `monitors_per_organization` limits (`409 limit_reached`).
- AC-33.1 Given a website scan request (`POST /projects/{project_id}/monitors/discover`) and bulk creation batch (`POST /projects/{project_id}/monitors/bulk`), private/loopback URLs return `422 blocked_target`, valid same-origin pages from HTML/sitemap are discovered with `already_monitored` markers, and `POST /projects/{project_id}/monitors/bulk` creates new monitors while skipping duplicates and rejecting batches exceeding `monitors_per_organization` with `409 limit_reached`.

## 5. Non-functional requirements

| ID | Category | Requirement |
|---|---|---|
| NFR-01 | Performance | API p95 latency < 300 ms for reads, < 500 ms for writes (excluding async jobs) at target scale. |
| NFR-02 | Performance | Dashboard pages render meaningful content (LCP) < 2.5 s on a mid-range laptop with a cold cache. |
| NFR-03 | Scalability | Support 5,000 active monitors (~1,000 checks/min) with 2 check-worker containers; scale horizontally by adding workers. |
| NFR-04 | Availability | Platform target 99.5% monthly. Scheduler and workers recover automatically after restarts without losing monitors. |
| NFR-05 | Detection | Failure → incident p95 < 3 minutes for 1-minute monitors with threshold 2. |
| NFR-06 | Security | OWASP ASVS Level 2 controls for authentication, session, access control, input validation. See [12-SECURITY](12-SECURITY.md). |
| NFR-07 | Privacy | Organization data isolation enforced in every query; data export and account deletion available. |
| NFR-08 | Reliability | Webhook processing is idempotent; jobs are retry-safe. |
| NFR-09 | Observability | Structured JSON logs with request ID; health endpoints; worker queue-length metrics. |
| NFR-10 | Maintainability | Modular monolith; backend test coverage ≥ 80% lines overall, ≥ 95% for security-critical modules. |
| NFR-11 | Accessibility | WCAG 2.1 AA: keyboard navigation, focus states, color contrast ≥ 4.5:1, status never conveyed by color alone. |
| NFR-12 | Responsiveness | All pages usable at 360 px width; primary layouts optimized for ≥ 1280 px. |
| NFR-13 | Browser support | Latest 2 versions of Chrome, Edge, Firefox, Safari. |
| NFR-14 | Cost | AI usage capped per organization per day; LLM calls have token limits. |
| NFR-15 | Data retention | As in FR-23.2; audit logs retained 1 year. |
| NFR-16 | Internationalization | v1.0 English only; all dates in user time zone; text in components kept in one place per page to ease later translation. |

## 6. Limits (v1.0 defaults)

| Limit | Default |
|---|---|
| Organizations per user | 10 |
| Members per organization | 25 |
| Projects per organization | 20 |
| Monitors per organization | 50 |
| Minimum check interval | 60 s |
| Notification channels per organization | 10 |
| AI analyses per organization per day | 20 |
| Code suggestions per organization per day | 10 |
| Reports per organization per day | 20 |

Limits are enforced in the backend services and return `409 limit_reached` (see [08-API-DOCUMENTATION](08-API-DOCUMENTATION.md) §4).

## 7. Out of scope
See [01-PROJECT-OVERVIEW](01-PROJECT-OVERVIEW.md) §6.2.
