# 01 — Project Overview

> **Product name:** StackWatch (confirmed by the project owner on 2026-12-06; the earlier working name "PulseOps" is not used anywhere in the product, code or docs)
> **Document owner:** Product / Architecture
> **Status:** Approved baseline for v1.0
> **Related:** [02-PRD](02-PRD.md) · [04-SYSTEM-ARCHITECTURE](04-SYSTEM-ARCHITECTURE.md) · [15-ROADMAP](15-ROADMAP.md)

---

## 1. One-sentence summary

StackWatch is an AI-assisted deployment intelligence and application monitoring platform that watches your production URLs and API endpoints, links every change in health to the GitHub deployment that preceded it, and explains — with evidence — what probably went wrong and how it could be fixed.

## 2. The problem

Small and medium software teams ship to production many times per week. When something breaks, they usually face the same questions:

1. **Is it down?** Uptime tools answer this, but only this.
2. **When did it start, and what changed?** The answer is spread across GitHub, the CI system, the hosting provider and chat messages.
3. **Was it the last deployment?** Teams guess by comparing timestamps by hand.
4. **Did it get slower?** Performance regressions are rarely noticed until users complain, because nobody compares "before" with "after" a release.
5. **What should we do about it?** An engineer has to read logs, diffs and code under pressure.

Existing tools solve pieces of this:

| Tool category | What it does well | What it misses |
|---|---|---|
| Uptime monitors | "Up/down" and response time | No link to code or deployments |
| APM / observability suites | Deep telemetry | Expensive, need agents/SDKs, complex for small teams |
| CI/CD dashboards | Build and deploy status | No production health after the deploy |
| Error trackers | Exceptions with stack traces | Need SDK integration; no synthetic uptime or deploy comparison |

The gap is a **simple, agent-free tool that correlates production health with deployments and gives a careful, evidence-based explanation**.

## 3. The solution

StackWatch combines four capabilities in one product:

1. **Synthetic monitoring** — scheduled HTTP checks of websites and API endpoints, response-time tracking and SSL certificate expiry checks. No agent or SDK is required.
2. **Deployment intelligence** — a GitHub App receives deployment, workflow and push events, builds a deployment and commit history, and automatically compares performance **before and after** each deployment to detect regressions.
3. **Incident management** — failures and regressions become incidents with a timeline, severity, acknowledgement, resolution and notifications (email and Discord).
4. **AI analysis (evidence-based)** — an LLM receives a curated *evidence bundle* (check results, error responses, deployment metadata, and — only if the user separately authorizes it — relevant source files) and returns a structured analysis: possible causes with confidence levels, cited evidence, missing evidence and recommended actions. With source access, it can propose a code change shown side by side with the original. A Pull Request is created **only** after a user explicitly approves the exact change.

## 4. Target users

| Persona | Description | Primary need |
|---|---|---|
| **Solo developer / indie hacker** ("Priya") | Runs 1–5 production apps, deploys from GitHub | Know immediately when something breaks and why |
| **Startup engineering lead** ("Marcus") | Team of 3–15 engineers, several services | Catch regressions caused by releases; less time debugging |
| **Agency / freelancer** ("Elena") | Maintains client sites and APIs | Uptime proof, monthly reports, SSL expiry warnings |
| **On-call engineer** ("Sam") | Responds to incidents | Fast context: what changed, what failed, what to try |

Non-target users for v1.0: large enterprises needing SSO/SAML, compliance certifications, on-premise installation or distributed tracing.

## 5. Key differentiators

1. **Deployment-aware by default.** Every chart shows deployment markers; every deployment gets an automatic before/after comparison.
2. **No agent, no SDK.** Value starts as soon as a URL and a GitHub repository are connected.
3. **Honest AI.** Every AI claim must reference evidence collected by StackWatch. The AI states confidence levels, lists missing evidence and never claims certainty without proof. The UI says "possible cause", never "root cause found".
4. **Least-privilege GitHub access.** The default GitHub App can only read metadata, deployments and workflow runs. Source-code access is a *separate* GitHub App and a *separate* per-repository consent inside StackWatch. Either can be revoked at any time.
5. **Human-in-the-loop changes.** StackWatch never pushes code, never merges, never deploys. It can open a draft Pull Request only after a user with the right role approves the exact diff.
6. **Built for small teams.** A clean, calm interface; sensible defaults; one-page setup.

## 6. Product boundaries

### 6.1 In scope for v1.0

- Email/password authentication, email verification, password reset, session management.
- Organizations (workspaces) with members and roles: `owner`, `admin`, `member`, `viewer`.
- Projects that group monitors, a GitHub repository and deployments.
- HTTP (website) monitors and API monitors with assertions.
- SSL certificate expiry and validity monitoring.
- Background scheduling with Celery; check intervals of 1, 5, 15, 30 or 60 minutes.
- GitHub App ("StackWatch Core") integration with deployments, workflow runs and pushes.
- Optional second GitHub App ("StackWatch Code Access") for source reads and Pull Requests.
- A deployment ingest API for teams that deploy without GitHub Deployments (e.g. from a GitHub Actions step).
- Before/after deployment comparison and automatic performance-regression detection.
- Incidents with timeline, acknowledgement, notes and resolution.
- AI root-cause suggestions, AI incident reports, AI code suggestions with side-by-side comparison.
- Approval-based draft Pull Request creation and fix verification (CI check results + post-deploy health).
- Email and Discord notifications.
- Monitoring history, CSV/JSON exports, a printable report page and Markdown incident reports.
- Audit log of security-relevant actions.

### 6.2 Explicitly out of scope for v1.0

| Not included | Reason / where it might appear |
|---|---|
| Running user code or user tests on StackWatch infrastructure | Security risk; verification uses the user's own GitHub Actions instead |
| Automatic merges, pushes to existing branches or deployments | Product rule: never modify or deploy without approval |
| Agents, SDKs, log ingestion, distributed tracing | Keeps the product simple; error-event ingestion is a post-v1.0 roadmap item |
| Multi-region check execution | Post-v1.0 (Phase 11) |
| Public status pages | Post-v1.0 |
| Slack, PagerDuty, SMS | Post-v1.0 (email and Discord only in v1.0) |
| Billing, plans, payments | Post-v1.0; v1.0 uses fixed per-organization limits |
| SSO/SAML, TOTP 2FA | 2FA is a post-v1.0 item; SSO is not planned for v1.x |
| GitLab / Bitbucket | Not planned for v1.x |
| Server-side PDF rendering | v1.0 provides a print-optimized report page; the browser saves it as PDF |
| Dark theme | Design tokens are prepared; theme ships post-v1.0 |

### 6.3 Non-negotiable product rules

These rules apply to every feature and are repeated in [AGENTS.md](../AGENTS.md) and [12-SECURITY](12-SECURITY.md):

1. Never modify a user's repository automatically.
2. Never push code or create a Pull Request without explicit approval of the exact diff by an authorized user.
3. Start with minimum GitHub permissions; source-code access is optional and separately authorized.
4. Never expose GitHub tokens, API keys or other secrets — not in the UI, logs, AI prompts or error messages.
5. AI output must be based on collected evidence and must not claim certainty without proof.
6. Never deploy a change automatically.
7. Isolate every organization's projects and data.
8. Prevent SSRF when requesting user-provided URLs.
9. Apply rate limits, timeouts, webhook signature verification and audit logging.

## 7. Glossary

| Term | Meaning |
|---|---|
| **Organization** | A workspace that owns projects, members, integrations and notification channels. Every user gets a personal organization at sign-up. |
| **Project** | A production application. Has monitors, an optional connected repository and deployments. |
| **Monitor** | A scheduled check of one URL. Type `http` (website) or `api` (endpoint with method, headers, body and assertions). |
| **Check result** | The outcome of a single monitor execution. |
| **Rollup** | Hourly aggregate of check results used for charts and reports. |
| **Deployment** | A release of a project, received from GitHub or the ingest API, with commit SHA and timestamps. |
| **Comparison** | Before/after statistics of a monitor around a deployment. |
| **Regression** | A comparison whose "after" window is significantly worse than the "before" window (rules in [10-MONITORING-ENGINE](10-MONITORING-ENGINE.md)). |
| **Incident** | A tracked problem (downtime, regression, SSL problem, failed deployment) with a lifecycle. |
| **Evidence bundle** | The curated, redacted set of facts given to the AI for one analysis. |
| **Analysis** | A structured AI output for an incident. |
| **Code suggestion** | A proposed source change produced by the AI, validated by the server, shown as a diff. |
| **Pull Request proposal** | The approved, server-created draft PR for a code suggestion, plus its verification status. |
| **Core App / Code Access App** | The two GitHub Apps used by StackWatch (see [09-GITHUB-INTEGRATION](09-GITHUB-INTEGRATION.md)). |

## 8. Success metrics (first 6 months after launch)

| Metric | Target |
|---|---|
| Time from sign-up to first active monitor | Median < 5 minutes |
| Share of new organizations that connect GitHub | > 50% |
| Detection latency (failure → incident opened, 1-minute monitors) | p95 < 3 minutes |
| False-positive incident rate (incidents closed as "not a real problem") | < 5% |
| AI analyses rated "helpful" | > 60% of rated analyses |
| Monthly platform availability (API + checks) | ≥ 99.5% |
| Security incidents involving customer data or tokens | 0 |

## 9. Assumptions and constraints

- Team: 2–4 engineers. Architecture must be operable by one on-call person.
- Initial scale target: 500 organizations, 5,000 active monitors, ~1,000 checks per minute on average, ~45 million check results per month with 30-day raw retention (see capacity notes in [04-SYSTEM-ARCHITECTURE](04-SYSTEM-ARCHITECTURE.md)).
- Single region hosting in v1.0. Checks originate from that region.
- LLM provider is configurable; the product must work (minus AI features) without one.
- All times are stored in UTC and displayed in the user's browser time zone.
