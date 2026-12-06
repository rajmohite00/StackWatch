# StackWatch

**AI-assisted deployment intelligence and application monitoring for small software teams.**

StackWatch watches your production websites and API endpoints, links every change in health to the GitHub deployment that preceded it, compares performance before and after each release, and explains — with cited evidence — what probably went wrong. With your explicit, separate permission it can read relevant source files, propose a code change side by side with the original, and open a **draft** Pull Request only after you approve the exact diff. It never merges, never pushes to existing branches and never deploys.

> **Status:** documentation foundation (pre-implementation). Build order is defined in [docs/15-ROADMAP.md](docs/15-ROADMAP.md).

---

## Features

| Area | Capabilities |
|---|---|
| Accounts | Email/password auth, email verification, password reset, sessions, organizations with `owner`/`admin`/`member`/`viewer` roles, invitations |
| Monitoring | Website (HTTP) and API monitors with methods, headers, body and assertions; status codes; response-time phases; 1–60 min intervals; SSL certificate expiry and validity; uptime history |
| Deployments | GitHub App integration (read-only Core App), deployments from GitHub Deployments, workflow runs, pushes or a CI ingest API; commit history; deployment markers on charts |
| Intelligence | Automatic before/after deployment comparison; performance regression detection with clear rules |
| Incidents | Downtime, regression, SSL and failed-deployment incidents with timeline, acknowledgement, notes, auto-resolution |
| AI | Evidence-based possible causes with confidence levels and citations, AI incident reports, optional source-aware code suggestions with diff view |
| GitHub write (opt-in) | Separate Code Access App + per-project grant; draft PR after explicit approval; CI status and post-deploy fix verification |
| Notifications | Email and Discord with throttling and delivery log |
| Reports | Check history, CSV/JSON exports, printable reports, Markdown incident reports |
| Security | Tenant isolation, SSRF protection, rate limits, webhook signature verification, encrypted secrets, audit log |

## Technology stack

| Layer | Technologies |
|---|---|
| Frontend | Next.js (App Router), TypeScript, Tailwind CSS, shadcn/ui, Recharts, TanStack Query |
| Backend | Python 3.12, FastAPI, SQLAlchemy 2.0, Alembic, Pydantic v2 |
| Database | PostgreSQL 16 |
| Background jobs | Redis 7, Celery 5 (+ beat) |
| Integrations | GitHub Apps, GitHub Webhooks, GitHub Actions, SMTP, Discord webhooks |
| AI | Provider-independent `LLMProvider` interface with structured (JSON schema) outputs |
| Testing | Pytest, Playwright, Vitest |
| Infrastructure | Docker, Docker Compose, Caddy, GitHub Actions CI/CD |

Details and rationale: [docs/03-TECH-STACK.md](docs/03-TECH-STACK.md).

## Architecture overview

```mermaid
flowchart LR
    browser([Browser]) --> caddy[Caddy]
    github([GitHub]) -- signed webhooks --> caddy
    caddy -- "/*" --> web[Next.js web]
    caddy -- "/api/*" --> api[FastAPI API]
    api --> pg[(PostgreSQL)]
    api --> redis[(Redis)]
    beat[Celery beat] --> redis
    workers[Celery workers<br/>checks · webhooks · analysis · notifications] --> pg
    workers --> redis
    workers -- SSRF-guarded checks --> targets([Monitored URLs])
    workers -- installation tokens --> github
    workers -- redacted evidence --> llm([LLM provider])
    workers --> notify([SMTP / Discord])
```

A **modular monolith**: one backend codebase runs as the API, check workers, core workers and the scheduler; the frontend only talks to `/api/v1`. See [docs/04-SYSTEM-ARCHITECTURE.md](docs/04-SYSTEM-ARCHITECTURE.md).

## Repository structure

```
stackwatch/
├─ apps/
│  ├─ web/                 # Next.js frontend (+ Playwright e2e, Vitest)
│  └─ api/                 # FastAPI API, Celery workers, Alembic, Pytest
├─ infra/                  # Caddy, firewall script, mock-target service
├─ docs/                   # Product & engineering documentation (see index below)
├─ docker-compose*.yml
├─ .env.example
├─ Makefile
├─ AGENTS.md               # Rules for AI coding agents and contributors
├─ CLAUDE.md               # Claude Code workflow (imports AGENTS.md)
└─ README.md
```

## Getting started

### Prerequisites
- Docker 24+ with Docker Compose v2
- Node.js 22 LTS and pnpm 9 (`corepack enable`)
- Python 3.12 and [uv](https://docs.astral.sh/uv/)
- `make` (optional; on Windows use Git Bash or the raw commands below)

### Setup
```bash
git clone <your-fork-url> stackwatch && cd stackwatch
cp .env.example .env
docker compose up -d postgres redis mailpit mock-target
cd apps/api && uv sync && uv run alembic upgrade head && uv run python -m app.scripts.seed && cd ../..
cd apps/web && pnpm install && cd ../..
make dev        # or start each process manually (see docs/14-DEPLOYMENT.md §2.2)
```
Open http://localhost:3000 and sign in with `dev@stackwatch.local` and the `SEED_USER_PASSWORD` from your `.env`. Captured emails: http://localhost:8025. API docs: http://localhost:8000/api/v1/docs.

GitHub features need development GitHub Apps and a webhook tunnel: [docs/14-DEPLOYMENT.md §2.4](docs/14-DEPLOYMENT.md).

## Environment configuration

Copy `.env.example` to `.env`. Defaults work for local development with the `fake` LLM provider. **Never commit `.env` or real secrets.** Key variables (full list in [docs/14-DEPLOYMENT.md §4](docs/14-DEPLOYMENT.md)):

```dotenv
# --- Core ---
APP_ENV=development
PUBLIC_APP_URL=http://localhost:3000
DATABASE_URL=postgresql+psycopg://stackwatch:stackwatch@localhost:5432/stackwatch
REDIS_URL=redis://localhost:6379/0
CELERY_BROKER_URL=redis://localhost:6379/1
SECRET_KEY=change-me-to-64-random-chars
ENCRYPTION_KEYS=change-me-generate-a-fernet-key
SESSION_COOKIE_SECURE=false

# --- Email (Mailpit locally) ---
SMTP_HOST=localhost
SMTP_PORT=1025
SMTP_USERNAME=
SMTP_PASSWORD=
SMTP_USE_TLS=false
EMAIL_FROM="StackWatch <noreply@stackwatch.example.com>"

# --- GitHub Core App (read-only) ---
GITHUB_APP_ID=
GITHUB_APP_SLUG=
GITHUB_APP_CLIENT_ID=
GITHUB_APP_CLIENT_SECRET=
GITHUB_APP_PRIVATE_KEY_PATH=./apps/api/.secrets/github_core.pem
GITHUB_WEBHOOK_SECRET=change-me

# --- GitHub Code Access App (optional) ---
GITHUB_CODE_APP_ID=
GITHUB_CODE_APP_SLUG=
GITHUB_CODE_APP_CLIENT_ID=
GITHUB_CODE_APP_CLIENT_SECRET=
GITHUB_CODE_APP_PRIVATE_KEY_PATH=./apps/api/.secrets/github_code.pem
GITHUB_CODE_WEBHOOK_SECRET=change-me

# --- AI (fake = deterministic local provider; empty = AI disabled) ---
LLM_PROVIDER=fake
LLM_MODEL=
LLM_API_KEY=
LLM_BASE_URL=

# --- Monitoring ---
# development only; the app refuses to start with this set to true in production
CHECK_ALLOW_PRIVATE_TARGETS=true

# --- Frontend ---
API_INTERNAL_URL=http://localhost:8000
NEXT_PUBLIC_APP_NAME=StackWatch

# --- Dev seed ---
SEED_USER_PASSWORD=change-me-locally
```

## Development commands

| Task | `make` | Raw command |
|---|---|---|
| Start full stack in Docker | `make dev` | `docker compose --profile app up --build` |
| API server | — | `cd apps/api && uv run uvicorn app.main:app --reload --port 8000` |
| Check worker | — | `cd apps/api && uv run celery -A app.workers.celery_app worker -Q checks --pool threads --concurrency 16 -l info` |
| Core worker | — | `cd apps/api && uv run celery -A app.workers.celery_app worker -Q webhooks,analysis,notifications,default -l info` |
| Scheduler | — | `cd apps/api && uv run celery -A app.workers.celery_app beat -l info` |
| Web dev server | — | `cd apps/web && pnpm dev` |
| Migrate DB | `make migrate` | `cd apps/api && uv run alembic upgrade head` |
| New migration | `make migration m="slug"` | `cd apps/api && uv run alembic revision --autogenerate -m "slug"` |
| Seed dev data | `make seed` | `cd apps/api && uv run python -m app.scripts.seed` |
| Lint | `make lint` | `cd apps/api && uv run ruff check . && uv run ruff format --check . && uv run lint-imports` · `cd apps/web && pnpm lint` |
| Type check | `make typecheck` | `cd apps/api && uv run mypy app` · `cd apps/web && pnpm typecheck` |
| Backend tests | `make test` | `cd apps/api && uv run pytest` |
| Frontend unit tests | `make test` | `cd apps/web && pnpm test` |
| E2E tests | `make e2e` | `docker compose -f docker-compose.yml -f docker-compose.e2e.yml up -d && cd apps/web && pnpm test:e2e` |
| Regenerate API types | `make api-types` | `cd apps/web && pnpm api:types` |

## Documentation index

| # | Document | What it covers |
|---|---|---|
| — | [AGENTS.md](AGENTS.md) | Canonical rules for AI agents and contributors: non-negotiables, conventions, Definition of Done |
| — | [CLAUDE.md](CLAUDE.md) | Claude Code workflow notes (imports AGENTS.md) |
| 01 | [Project Overview](docs/01-PROJECT-OVERVIEW.md) | Problem, solution, users, differentiators, boundaries, glossary |
| 02 | [PRD](docs/02-PRD.md) | Features F-01–F-25, roles, journeys, functional/non-functional requirements, acceptance criteria, limits |
| 03 | [Tech Stack](docs/03-TECH-STACK.md) | Every technology, purpose, alternatives, rationale, dependency policy |
| 04 | [System Architecture](docs/04-SYSTEM-ARCHITECTURE.md) | Diagrams, containers, modules, jobs, data and integration flows, capacity |
| 05 | [Frontend Guide](docs/05-FRONTEND-GUIDE.md) | Pages, navigation, design system, components, states, responsive layouts |
| 06 | [Backend Guide](docs/06-BACKEND-GUIDE.md) | Module structure, services, auth, errors, logging, tasks, migrations, versioning |
| 07 | [Database Schema](docs/07-DATABASE-SCHEMA.md) | Tables, columns, keys, indexes, relationships, retention |
| 08 | [API Documentation](docs/08-API-DOCUMENTATION.md) | Endpoints, auth, schemas, status codes, error format |
| 09 | [GitHub Integration](docs/09-GITHUB-INTEGRATION.md) | Two GitHub Apps, OAuth-verified install, permissions, webhooks, PR approval workflow |
| 10 | [Monitoring Engine](docs/10-MONITORING-ENGINE.md) | Scheduling, checks, assertions, uptime, baselines, regression rules, SSL |
| 11 | [AI Engine](docs/11-AI-ENGINE.md) | Evidence, redaction, prompts, structured outputs, validation, code suggestions |
| 12 | [Security](docs/12-SECURITY.md) | Threat model, auth, isolation, secrets, SSRF, rate limits, webhooks, audit |
| 13 | [Testing](docs/13-TESTING.md) | Test levels, per-feature test requirements, security tests, Playwright, release checklist |
| 14 | [Deployment](docs/14-DEPLOYMENT.md) | Local dev, Compose, production architecture, env vars, CI/CD, deploy steps, DR |
| 15 | [Roadmap](docs/15-ROADMAP.md) | Phases 0–11 with dependencies, deliverables and completion checklists |

## Product guarantees

- StackWatch **never** modifies your repository automatically, never merges and never deploys.
- Source-code access is optional, separately installed and separately granted, and revocable at any time.
- AI explanations are labelled as possible causes, cite the evidence they rely on, and state their confidence.

## License

To be decided by the project owner before the first public release.
