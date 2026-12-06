# 04 — System Architecture

> **Related:** [03-TECH-STACK](03-TECH-STACK.md) · [06-BACKEND-GUIDE](06-BACKEND-GUIDE.md) · [09-GITHUB-INTEGRATION](09-GITHUB-INTEGRATION.md) · [10-MONITORING-ENGINE](10-MONITORING-ENGINE.md) · [11-AI-ENGINE](11-AI-ENGINE.md) · [14-DEPLOYMENT](14-DEPLOYMENT.md)

## 1. Architectural style

StackWatch is a **modular monolith**:

- **One backend codebase** (`apps/api`) that runs as several processes: the HTTP API (FastAPI + uvicorn), Celery workers (per queue) and Celery beat (scheduler). All processes share the same modules, models and services.
- **One frontend** (`apps/web`, Next.js) that only renders UI and talks to the backend through the versioned REST API (`/api/v1`). It contains **no business logic and no database access**.
- **One PostgreSQL database** — the single source of truth.
- **One Redis** — broker, rate limits and caches. Never the source of truth.

Why not microservices? A team of 2–4 engineers gains nothing from network boundaries between modules; it loses transactional consistency and debuggability. Module boundaries are enforced in code instead (see [06-BACKEND-GUIDE](06-BACKEND-GUIDE.md) §3). If one part ever needs independent scaling, the check workers already run as a separate container and can be extracted first.

## 2. Context diagram

```mermaid
flowchart LR
    user([User's browser])
    gh[(GitHub<br/>API + Webhooks)]
    targets[(Monitored websites<br/>and APIs)]
    llm[(LLM provider)]
    smtp[(SMTP provider)]
    discord[(Discord webhooks)]
    ci[(Customer GitHub Actions)]

    subgraph SW[StackWatch]
      direction TB
      proxy[Caddy reverse proxy]
      web[Next.js web]
      api[FastAPI API]
      workers[Celery workers]
      beat[Celery beat]
      pg[(PostgreSQL)]
      redis[(Redis)]
    end

    user -- HTTPS --> proxy
    proxy -- "/*" --> web
    proxy -- "/api/*" --> api
    gh -- "signed webhooks" --> proxy
    ci -- "deploy token<br/>POST /api/v1/ingest/deployments" --> proxy
    api --> pg
    api --> redis
    beat --> redis
    workers --> pg
    workers --> redis
    workers -- "HTTP/TLS checks<br/>(SSRF-guarded)" --> targets
    workers -- "installation tokens" --> gh
    workers -- "evidence bundle (redacted)" --> llm
    workers --> smtp
    workers --> discord
```

## 3. Container diagram and responsibilities

```mermaid
flowchart TB
    subgraph Edge
      caddy[caddy<br/>TLS, routing, security headers]
    end
    subgraph App
      web[web<br/>Next.js :3000]
      api[api<br/>FastAPI/uvicorn :8000]
    end
    subgraph Background
      beat[beat<br/>Celery beat - single instance]
      wchecks[worker-checks<br/>queue: checks<br/>pool: threads]
      wcore[worker-core<br/>queues: webhooks, analysis,<br/>notifications, default]
    end
    subgraph Data
      pg[(postgres :5432)]
      redis[(redis :6379)]
    end
    caddy --> web
    caddy --> api
    web -. "server-side fetch of /api/v1/auth/me<br/>(cookie forwarded)" .-> api
    api --> pg
    api --> redis
    beat --> redis
    wchecks --> redis
    wchecks --> pg
    wcore --> redis
    wcore --> pg
```

| Container | Responsibility | Must NOT |
|---|---|---|
| `caddy` | TLS, HTTP→HTTPS redirect, route `/api/*` to `api`, everything else to `web`, security headers, request size limit (1 MB for normal routes, 25 MB for `/api/v1/webhooks/*`) | Contain business rules |
| `web` | Render pages, client-side data fetching, forms, charts, diff viewer; redirect unauthenticated users | Access the database, hold secrets other than its own config, call GitHub/LLM directly |
| `api` | Authentication, authorization, validation, CRUD, webhook signature verification and persistence, enqueuing jobs, read models for dashboards | Perform slow work in the request (checks, LLM calls, GitHub writes > 1 call, emails) — these are enqueued |
| `beat` | Emit periodic tasks: dispatch due checks every 15 s, SSL checks hourly sweep, rollups, partition maintenance, retention cleanup | Execute work itself; exactly **one** beat instance may run |
| `worker-checks` | Execute HTTP/API and SSL checks, write results, update monitor state, open/resolve `monitor_down` incidents | Call the LLM or GitHub |
| `worker-core` | Process webhooks, deployment comparisons, AI analyses, code suggestions, PR creation, PR verification, notifications, reports, maintenance | Accept inbound network connections |
| `postgres` | Durable state | — |
| `redis` | Celery broker (DB 1), rate limits and caches (DB 0) | Hold data that cannot be recomputed |

## 4. Backend module map

```mermaid
flowchart LR
    subgraph core[app/core]
      config; db; security; errors; logging; ratelimit; crypto; netguard; http_client
    end
    auth --> users
    organizations --> users
    projects --> organizations
    github --> organizations
    github --> projects
    monitors --> projects
    checks --> monitors
    checks --> incidents
    deployments --> projects
    deployments --> github
    comparisons --> deployments
    comparisons --> checks
    comparisons --> incidents
    incidents --> projects
    incidents --> notifications
    ai --> incidents
    ai --> github
    suggestions --> ai
    suggestions --> github
    notifications --> organizations
    reports --> checks
    reports --> incidents
    audit
```

Arrows mean "may call the public service functions of". Every module may use `app/core` and `audit`. Cycles are forbidden; when two modules must react to each other, use a domain event dispatched through a Celery task (e.g. `incidents` → `notifications` and `incidents` → `ai` are triggered by enqueuing tasks after commit, not by direct imports back).

## 5. Background jobs

| Task name | Queue | Trigger | Time limit (soft/hard) | Retries |
|---|---|---|---|---|
| `checks.dispatch_due` | `checks` | beat, every 15 s | 10 s / 14 s | none (next tick retries) |
| `checks.run_check` | `checks` | dispatcher, confirmation re-check | 40 s / 45 s | none (failure is a result) |
| `checks.dispatch_ssl_due` | `checks` | beat, hourly (selects monitors with `next_ssl_check_at <= now()`) | 30 s | none |
| `checks.run_ssl_check` | `checks` | SSL dispatcher (every 12 h per monitor), monitor URL change | 20 s / 25 s | 1 |
| `checks.rollup_hour` | `default` | beat, minute 5 of every hour | 120 s / 150 s | 3 |
| `maintenance.manage_partitions` | `default` | beat, daily 01:00 UTC | 300 s | 3 |
| `maintenance.retention_cleanup` | `default` | beat, daily 02:00 UTC | 600 s | 3 |
| `github.process_webhook` | `webhooks` | API after storing a delivery | 60 s / 90 s | 5, exponential |
| `github.sync_installation` | `webhooks` | installation events, manual "Resync" | 120 s | 3 |
| `comparisons.dispatch_due` | `analysis` | beat, every minute (deployments whose early/final evaluation time has passed and is not yet done) | 30 s | none |
| `comparisons.evaluate_deployment` | `analysis` | comparison dispatcher | 120 s | 3 |
| `ai.run_analysis` | `analysis` | incident opened (AI enabled), manual request | 180 s / 200 s | 2 (provider errors only) |
| `suggestions.generate` | `analysis` | user request | 180 s / 200 s | 1 |
| `suggestions.create_pull_request` | `analysis` | user approval | 120 s | 3 (idempotent steps) |
| `suggestions.dispatch_due_verifications` | `analysis` | beat, every 5 minutes (proposals whose verification window has ended or expired) | 60 s | none |
| `suggestions.verify_fix` | `analysis` | PR / check / deployment webhooks, verification dispatcher | 120 s | 3 |
| `notifications.deliver` | `notifications` | domain events | 30 s | 3, exponential (30 s, 2 min, 10 min) |
| `reports.generate` | `default` | user request | 300 s | 1 |
| `auth.send_email` | `notifications` | signup, reset, invitation | 30 s | 3 |

Rules for every task (see [06-BACKEND-GUIDE](06-BACKEND-GUIDE.md) §9): accept only IDs (never ORM objects or secrets) as arguments, be idempotent, open their own DB session, log start/finish with the task ID, and enqueue follow-up tasks only **after** the DB transaction commits.

**No long ETA tasks.** Delays longer than a few minutes (comparisons at T+15/T+60, fix verification windows) are driven by state in PostgreSQL and periodic dispatchers, not by Celery `eta`/`countdown`: with a Redis broker, tasks scheduled further ahead than the visibility timeout are redelivered, and Redis is not a source of truth. Short countdowns (confirmation re-checks 20 s, auto-analysis 60 s, notification retries ≤ 10 min) are allowed.

Celery settings: `broker_transport_options={"visibility_timeout": 3600}`, `task_acks_late=True`, `worker_prefetch_multiplier=1` (core) / `4` (checks), `task_reject_on_worker_lost=True`, JSON serializer only, results backend disabled (state is stored in PostgreSQL).

## 6. Key data flows

### 6.1 Scheduled check → incident → notification → AI

```mermaid
sequenceDiagram
    autonumber
    participant B as beat
    participant D as checks.dispatch_due
    participant W as checks.run_check
    participant T as Target URL
    participant DB as PostgreSQL
    participant N as notifications.deliver
    participant A as ai.run_analysis
    B->>D: every 15 s
    D->>DB: SELECT due monitors FOR UPDATE SKIP LOCKED;<br/>set next_check_at = now + interval
    D->>W: enqueue run_check(monitor_id, scheduled_at)
    W->>W: netguard: resolve DNS, validate IPs
    W->>T: HTTP request (pinned IP, timeouts)
    T-->>W: response / error
    W->>DB: INSERT check_result; update monitor counters/state
    alt failures reach threshold
        W->>DB: INSERT incident (monitor_down) + incident_event
        W->>N: enqueue (incident.opened) after commit
        W->>A: enqueue (if project.ai_enabled) after commit
    else failure below threshold
        W->>W: enqueue confirmation re-check (countdown 20 s)
    else recovery threshold reached
        W->>DB: resolve incident
        W->>N: enqueue (incident.resolved)
    end
```

### 6.2 GitHub deployment → comparison → regression incident

```mermaid
sequenceDiagram
    autonumber
    participant GH as GitHub
    participant API as FastAPI /webhooks/github
    participant DB as PostgreSQL
    participant P as github.process_webhook
    participant C as comparisons.evaluate_deployment
    GH->>API: POST deployment_status (X-Hub-Signature-256)
    API->>API: verify HMAC on raw body (constant time)
    API->>DB: INSERT github_webhook_deliveries (unique delivery_id)
    API-->>GH: 202 Accepted
    API->>P: enqueue(delivery_id)
    P->>DB: upsert deployment (project via repository + source config)
    Note over P,C: comparisons.dispatch_due (every minute) enqueues<br/>evaluation once T+15 min (early) and T+60 min (final) have passed
    C->>DB: read check_results before/after windows
    C->>DB: INSERT deployment_comparisons (verdict)
    opt final verdict = regressed
        C->>DB: open performance_regression incident
    end
```

### 6.3 AI analysis and approval-based Pull Request

```mermaid
sequenceDiagram
    autonumber
    actor U as User (owner/admin)
    participant API as FastAPI
    participant AI as ai.run_analysis
    participant GHC as GitHub (Code Access App)
    participant L as LLM provider
    participant S as suggestions.*
    AI->>API: (reads DB) build evidence bundle
    opt code access grant active
        AI->>GHC: fetch compare diff + selected files (installation token)
    end
    AI->>AI: redact secrets, enforce size limits
    AI->>L: structured request (schema)
    L-->>AI: JSON
    AI->>AI: validate schema + evidence references
    U->>API: POST /analyses/{id}/code-suggestions
    API->>S: enqueue generate
    S->>GHC: fetch files at pinned base SHA
    S->>L: structured request
    S->>S: apply snippets, build diff, forbidden-path checks
    U->>API: POST /code-suggestions/{id}/pull-request<br/>{diff_sha256, confirm_repository}
    API->>API: role + grant + diff hash checks, audit log
    API->>S: enqueue create_pull_request
    S->>GHC: create branch, tree, commit, draft PR
    GHC-->>S: PR number/url
    Note over S,GHC: never merge, never push to existing branches
```

## 7. Integration flows summary

| Integration | Direction | Auth | Entry point |
|---|---|---|---|
| GitHub webhooks (Core App) | GitHub → StackWatch | HMAC SHA-256 (`GITHUB_WEBHOOK_SECRET`) | `POST /api/v1/webhooks/github` |
| GitHub webhooks (Code Access App) | GitHub → StackWatch | HMAC SHA-256 (`GITHUB_CODE_WEBHOOK_SECRET`) | `POST /api/v1/webhooks/github-code` |
| GitHub REST API | StackWatch → GitHub | App JWT → installation access token (1 h) | `app/modules/github/client.py` |
| GitHub user authorization (OAuth) | Browser ↔ GitHub ↔ StackWatch | OAuth code + `state`; user token used once, never stored | `GET /api/v1/github/callback` |
| Deployment ingest | Customer CI → StackWatch | Project deploy token (`Authorization: Bearer swd_...`) | `POST /api/v1/ingest/deployments` |
| LLM | StackWatch → provider | `LLM_API_KEY` | `app/modules/ai/providers/` |
| Email | StackWatch → SMTP | SMTP credentials | `app/modules/notifications/email.py` |
| Discord | StackWatch → Discord | Webhook URL (encrypted at rest) | `app/modules/notifications/discord.py` |

## 8. Request lifecycle (API)

1. Caddy terminates TLS, adds `X-Request-ID` if missing, forwards to uvicorn.
2. Middleware order: request ID & logging context → security headers (backup to Caddy) → rate limiting → session authentication (cookie) → CSRF check for unsafe methods (except webhooks and ingest, which use their own auth).
3. Router dependency resolves `CurrentUser` and, for resource routes, loads the resource **joined with membership of the current user** (authorization by query, see [12-SECURITY](12-SECURITY.md) §3).
4. Service performs business logic in a single transaction; writes audit entries in the same transaction.
5. After commit, follow-up Celery tasks are enqueued.
6. Errors are converted to the standard error format ([08-API-DOCUMENTATION](08-API-DOCUMENTATION.md) §4).

## 9. Frontend ↔ backend boundary

- Same-origin deployment: browser calls `/api/v1/...` on the same host; the session cookie is HTTP-only and never readable by JavaScript.
- Local development: Next.js `rewrites` proxy `/api/:path*` to `API_INTERNAL_URL` (default `http://localhost:8000`), so the same-origin model holds.
- The frontend's API client (`apps/web/lib/api/client.ts`) is the **only** place that calls `fetch` for the API. It attaches `X-CSRF-Token` from the `sw_csrf` cookie on unsafe methods and maps the error format to typed errors.
- Types are generated from `/api/v1/openapi.json` into `apps/web/lib/api/schema.d.ts` with `pnpm api:types`. CI fails if generated types are stale.

## 10. Capacity and feasibility check

| Concern | Estimate at target scale | Design answer |
|---|---|---|
| Check throughput | 5,000 monitors, avg interval 5 min ⇒ ~1,000 checks/min (~17/s); worst case all 1-minute ⇒ 83/s | One `worker-checks` container with `threads` pool concurrency 64 handles ~64 concurrent checks; with average 0.5 s/check ⇒ ~120 checks/s capacity. Run 2 containers for headroom and redundancy. |
| Check result storage | ~1.44 M rows/day, ~45 M/month; ~250 bytes/row ⇒ ~11 GB/month before indexes | Daily range partitions; drop partitions older than 30 days; hourly rollups (~3.6 M rows/month) kept 13 months. |
| Dashboard queries | Charts over 24 h use raw data (≤ 1,440 points per monitor); ≥ 7 d use rollups | Indexes on `(monitor_id, checked_at DESC)`; rollups pre-aggregate percentiles. |
| Dispatcher | `SELECT ... WHERE next_check_at <= now() AND status='active' ... FOR UPDATE SKIP LOCKED LIMIT 500` every 15 s | Partial index on `next_check_at WHERE status='active' AND deleted_at IS NULL`. Multiple dispatchers cannot double-schedule. |
| LLM cost | ≤ 20 analyses/org/day, ≤ ~30 k input tokens each | Hard caps on bundle size and daily counts ([11-AI-ENGINE](11-AI-ENGINE.md) §9). |
| GitHub rate limits | Installation tokens: 5,000 req/h per installation | Webhooks instead of polling; file fetch limits; token cache. |
| Database connections | `worker-checks` has 64 threads per container, but a check holds a DB connection only for its short read and write transactions (never during the HTTP request) | SQLAlchemy pool per process: `pool_size=10`, `max_overflow=10`, `pool_timeout=10 s`. Budget: api (4 uvicorn workers × 20) + 2 × worker-checks (20) + worker-core (4 processes × 5) + beat (2) ≈ 142 ⇒ managed PostgreSQL with `max_connections ≥ 200`, or PgBouncer (transaction mode) in front if the provider limit is lower. |
| Single points of failure | One VM in v1.0 | Managed PostgreSQL with backups; Compose `restart: unless-stopped`; documented restore drill ([14-DEPLOYMENT](14-DEPLOYMENT.md) §8). Accepted risk for 99.5% target. |

## 11. Cross-cutting standards

- **Time:** all timestamps `timestamptz` in UTC; ISO 8601 with `Z` in the API.
- **IDs:** UUID v4 for all public resources; `bigint` identity only for high-volume internal tables (`check_results`, `audit_logs`, `incident_events`, `github_webhook_deliveries`) which are never addressed alone in URLs except through their parent.
- **Logging:** JSON via structlog, fields `timestamp`, `level`, `event`, `request_id`, `task_id`, `user_id`, `organization_id`, `module`. Never log secrets, tokens, cookies, request headers of monitors, response bodies or source code.
- **Configuration:** environment variables only, loaded by `app/core/config.py` (`pydantic-settings`); the app refuses to start in `production` if required secrets are missing or insecure defaults are present.
- **Feature flags:** environment variables `FEATURE_*` (e.g. `FEATURE_CODE_SUGGESTIONS=true`) evaluated in the backend and exposed read-only via `GET /api/v1/meta`.
