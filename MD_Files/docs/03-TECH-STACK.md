# 03 — Technology Stack

> **Related:** [04-SYSTEM-ARCHITECTURE](04-SYSTEM-ARCHITECTURE.md) · [05-FRONTEND-GUIDE](05-FRONTEND-GUIDE.md) · [06-BACKEND-GUIDE](06-BACKEND-GUIDE.md) · [14-DEPLOYMENT](14-DEPLOYMENT.md)

This document explains every technology StackWatch uses, why it was chosen, and what was considered instead. **Adding a dependency that is not listed here requires updating this document in the same pull request** (see [AGENTS.md](../AGENTS.md) §6).

## 1. Version baseline

| Component | Version (pin minor in lockfiles) |
|---|---|
| Node.js | 22 LTS |
| pnpm | 9.x |
| Next.js | 15.x (App Router) |
| React | 19.x |
| TypeScript | 5.x (`strict: true`) |
| Tailwind CSS | 4.x |
| Python | 3.12 |
| uv (Python package manager) | latest 0.x |
| FastAPI | 0.115+ |
| SQLAlchemy | 2.0.x (synchronous sessions, typed `Mapped[]` style) |
| Alembic | 1.13+ |
| Pydantic | 2.x (+ `pydantic-settings`) |
| PostgreSQL | 16 |
| Redis | 7 |
| Celery | 5.4+ |
| Playwright | 1.4x |
| Pytest | 8.x |
| Docker Engine / Compose | 24+ / v2 |
| Caddy (reverse proxy, production) | 2.x |

## 2. Frontend

| Technology | Purpose | Alternatives considered | Why selected |
|---|---|---|---|
| **Next.js (App Router)** | Web application framework: routing, layouts, server rendering of the shell, build tooling | Vite + React Router, Remix | Mature, file-based routing with nested layouts suits a dashboard; large ecosystem; the team already knows React. We use it as a frontend only — all business logic lives in FastAPI. |
| **TypeScript** | Static typing | JavaScript | Catches errors early; API types are generated from the OpenAPI schema. |
| **Tailwind CSS** | Styling with utility classes and design tokens | CSS Modules, styled-components | Consistent spacing/colors via tokens, no runtime cost, required by shadcn/ui. |
| **shadcn/ui** (Radix UI primitives) | Accessible component source copied into the repo (`components/ui`) | MUI, Chakra, Mantine | We own the code, can make it look non-generic, accessible primitives (dialogs, menus, popovers). |
| **Recharts** | Response-time charts, uptime, comparison charts | Chart.js, ECharts, visx | React-native API, supports reference lines (deployment markers), small learning curve. |
| **TanStack Query** | Client-side data fetching, caching, polling, mutation states | SWR, plain `fetch` + `useEffect` | Built-in refetch intervals (30 s status refresh), retries, cache invalidation after mutations. Prevents ad-hoc loading/error logic. |
| **React Hook Form + Zod** | Forms and client-side validation | Formik, manual state | Recommended by shadcn/ui `Form`; Zod schemas mirror backend validation for instant feedback. The backend remains authoritative. |
| **openapi-typescript** (dev dependency) | Generates TypeScript types from FastAPI's OpenAPI schema | Hand-written types, orval | Types only, no runtime code; keeps frontend/backend contracts in sync. |
| **lucide-react** | Icons | Heroicons | Default for shadcn/ui; consistent stroke style. |
| **date-fns** | Date formatting in user time zone | Day.js, Luxon | Tree-shakeable, functional API. |
| **ESLint + Prettier** | Linting/formatting | Biome | Standard with Next.js; integrates with `next lint`. |

Not used on purpose: global state libraries (Redux, Zustand) — server state lives in TanStack Query, UI state in React; CSS-in-JS; a separate diff library (the API returns structured diff hunks; see [05-FRONTEND-GUIDE](05-FRONTEND-GUIDE.md) §6).

## 3. Backend

| Technology | Purpose | Alternatives considered | Why selected |
|---|---|---|---|
| **Python 3.12** | Backend language | Node.js, Go | Strong ecosystem for HTTP, data processing and LLM SDKs; readable for beginners. |
| **FastAPI** | HTTP API framework | Django REST Framework, Flask, Litestar | Pydantic integration, dependency injection for auth/authorization, automatic OpenAPI schema used by the frontend type generator. Route handlers are plain `def` functions (FastAPI runs them in a thread pool) so the same synchronous service code is shared by the API and the Celery workers. |
| **Pydantic v2** | Request/response schemas, settings, AI structured output validation | marshmallow, attrs | Fast, typed, and the same library validates LLM JSON output. |
| **SQLAlchemy 2.0 (sync)** | ORM and query builder | Django ORM, SQLModel, raw SQL, async SQLAlchemy | Explicit, typed, mature; supports PostgreSQL features (JSONB, partial indexes, `FOR UPDATE SKIP LOCKED`). Synchronous sessions were chosen over async so that API and workers share one code path; at our scale the thread pool is sufficient and simpler for beginners. |
| **psycopg 3** | PostgreSQL driver | psycopg2, asyncpg | Modern, maintained, binary wheels; supports a future move to async without changing drivers. |
| **Alembic** | Database migrations | Django migrations | The standard migration tool for SQLAlchemy. |
| **httpx** | Outgoing HTTP (checks, GitHub API, Discord, LLM REST) | requests, aiohttp | Sync and async APIs, fine-grained timeouts, custom transports (needed for SSRF-safe IP pinning). |
| **argon2-cffi** | Password hashing (Argon2id) | bcrypt, passlib | Current OWASP recommendation. |
| **cryptography** | Fernet/MultiFernet field encryption, TLS certificate parsing | PyNaCl | Widely audited; supports key rotation. |
| **PyJWT** | Signing GitHub App JWTs (RS256) | python-jose | Small and maintained. |
| **structlog** | Structured JSON logging | standard `logging` only | Context binding (request ID, org ID) and JSON output. |
| **certifi** | CA bundle for TLS verification | system store | Predictable across containers. |
| **uvicorn** | ASGI server | hypercorn | Standard for FastAPI; run with multiple workers in production. |
| **Ruff** | Linting and formatting | flake8 + black + isort | One fast tool. |
| **mypy** | Static type checking (`strict` on `app/core`, `app/modules/*/service.py`) | pyright | Mature, integrates with SQLAlchemy 2 typing. |
| **uv** | Dependency and virtualenv management, lockfile | pip-tools, Poetry | Fast, reproducible lockfile (`uv.lock`). |

## 4. Database

| Technology | Purpose | Alternatives | Why selected |
|---|---|---|---|
| **PostgreSQL 16** | Primary data store, including time-series check results | MySQL, TimescaleDB, ClickHouse | Strong consistency, JSONB, partial indexes, declarative partitioning. At our target scale (~45 M rows/month with daily partitions and 30-day retention) plain PostgreSQL is sufficient; TimescaleDB/ClickHouse add operational burden. Revisit if check volume grows 10×. |
| `citext` extension | Case-insensitive unique emails | lower() indexes | Simpler queries. |
| `pgcrypto` extension | `gen_random_uuid()` | uuid-ossp | Built into PostgreSQL contrib. |

## 5. Background processing

| Technology | Purpose | Alternatives | Why selected |
|---|---|---|---|
| **Redis 7** | Celery broker, rate-limit counters, short-lived caches (GitHub installation tokens, encrypted), distributed locks | RabbitMQ, PostgreSQL-based queues | One component for several needs; simple to operate. Redis is **not** a source of truth: losing it loses only in-flight jobs and caches, which the scheduler re-creates. |
| **Celery 5** | Task queue for checks, webhooks processing, comparisons, AI, notifications, reports; **Celery beat** for periodic tasks | RQ, Dramatiq, Arq | Mature, supports multiple queues, retries with backoff, time limits and beat scheduling. Tasks are synchronous Python functions. The `checks` worker runs Celery's `threads` pool (I/O-bound, high concurrency); other workers use the default `prefork` pool. |

Queues: `checks`, `webhooks`, `analysis` (comparisons + AI), `notifications`, `default` (reports, maintenance). Details in [04-SYSTEM-ARCHITECTURE](04-SYSTEM-ARCHITECTURE.md) §5.

## 6. AI

| Technology | Purpose | Alternatives | Why selected |
|---|---|---|---|
| **Internal `LLMProvider` interface** | Provider-independent structured generation | LangChain, LlamaIndex | A ~200-line interface we own is easier to test and audit than a framework. Providers implement `generate_structured(...)` returning a validated Pydantic model. |
| Provider adapters | `openai_compatible` (any OpenAI-compatible Chat Completions API with JSON schema output), `anthropic` (Messages API with tool-based structured output), `fake` (deterministic, for tests and local dev) | — | Covers hosted and self-hosted models; switching is configuration only. Adapters call the REST APIs with `httpx` — no vendor SDK dependency. |

See [11-AI-ENGINE](11-AI-ENGINE.md).

## 7. Integrations

| Technology | Purpose | Why |
|---|---|---|
| **GitHub Apps** (two apps: Core, Code Access) | Fine-grained, per-repository, revocable access; short-lived installation tokens | Better than OAuth Apps or personal access tokens: least privilege, bot identity for PRs, no long-lived user tokens. |
| **GitHub Webhooks** | Real-time deployment, workflow, installation, push, PR and check events | Avoids polling and rate limits. |
| **GitHub Actions** | (a) StackWatch's own CI/CD; (b) customers' CI used for fix verification; (c) optional customer step calling the deployment ingest API | Already where our users build. |
| **SMTP** | Email delivery (any provider: Postmark, SES, Mailgun…) | Provider-neutral; Mailpit captures mail locally. |
| **Discord webhooks** | Discord notifications | No bot or OAuth needed. |

## 8. Testing

| Technology | Purpose |
|---|---|
| **Pytest** (+ `pytest-cov`, `pytest-xdist`) | Backend unit, integration and API tests |
| **respx** | Mocking `httpx` calls (GitHub, Discord, LLM, monitored targets) |
| **Factory helpers** (plain functions in `tests/factories.py`) | Test data without an extra library |
| **Playwright** | End-to-end browser tests against the Docker Compose stack |
| **Vitest + Testing Library** | Frontend unit tests for components with logic (formatters, diff rendering, status mapping) |
| **Schemathesis** (CI, nightly) | Property-based API fuzzing from the OpenAPI schema |

Additional test tooling: **@axe-core/playwright** (automated accessibility checks in E2E), **Schemathesis** (listed above). Python's standard-library `difflib` builds code-suggestion diffs (no extra dependency).

## 8a. Code quality and security tooling (CI / development only)

| Tool | Purpose | Why |
|---|---|---|
| **import-linter** | Enforces backend module dependency rules ([06-BACKEND-GUIDE](06-BACKEND-GUIDE.md) §3) | Keeps the modular monolith modular |
| **gitleaks** | Secret scanning on every PR | Prevents committed credentials |
| **pip-audit** / **pnpm audit** | Dependency vulnerability scanning | Supply-chain hygiene |
| **Trivy** | Container image scanning | Catches vulnerable OS packages |
| **smee-client** (via `npx`, dev only) | Forwards GitHub webhooks to localhost | Local GitHub App development |

## 9. Infrastructure

| Technology | Purpose | Alternatives | Why selected |
|---|---|---|---|
| **Docker** | Reproducible images for web, api, worker, beat | Buildpacks | Standard. |
| **Docker Compose** | Local development and v1.0 production on a single VM | Kubernetes, ECS, Fly.io | A small team can operate it; Kubernetes is unnecessary at target scale. Migration path documented in [14-DEPLOYMENT](14-DEPLOYMENT.md) §9. |
| **Caddy** | TLS termination (automatic certificates), reverse proxy `/api/*` → FastAPI, rest → Next.js, security headers | Nginx, Traefik | Automatic HTTPS, short config. |
| **GitHub Actions** | CI (lint, type check, tests, build) and CD (build images to GHCR, deploy via SSH with manual approval) | GitLab CI, CircleCI | Code is on GitHub. |
| **GitHub Container Registry (GHCR)** | Image registry | Docker Hub, ECR | Integrated permissions with Actions. |
| **Managed PostgreSQL** (recommended in production) | Backups, point-in-time recovery | Self-managed in Compose | Reduces operational risk; Compose-managed Postgres is acceptable for staging. |
| **Mailpit** (development only) | Local SMTP capture with web UI | MailHog | Maintained. |

## 10. Dependency policy

1. Prefer the standard library and already-approved packages.
2. A new runtime dependency must: be actively maintained (release within 12 months), have a compatible license (MIT, BSD, Apache-2.0, ISC, MPL-2.0), and be justified in this file.
3. Lockfiles (`uv.lock`, `pnpm-lock.yaml`) are committed; CI fails if they are out of date.
4. Dependabot (or Renovate) opens weekly update PRs; security updates are merged within 7 days.
5. No dependency may be downloaded at runtime.
