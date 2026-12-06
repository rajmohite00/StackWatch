# 14 — Deployment and Operations

> **Related:** [03-TECH-STACK](03-TECH-STACK.md) · [04-SYSTEM-ARCHITECTURE](04-SYSTEM-ARCHITECTURE.md) · [12-SECURITY](12-SECURITY.md) · [13-TESTING](13-TESTING.md)

## 1. Repository layout (infrastructure-relevant parts)

```
stackwatch/
├─ apps/
│  ├─ web/            Dockerfile, next.config.ts, package.json
│  └─ api/            Dockerfile, pyproject.toml, alembic/, app/, tests/
├─ infra/
│  ├─ caddy/Caddyfile
│  ├─ firewall/docker-user.sh          # egress rules for check workers (§6.4)
│  └─ mock-target/                     # tiny configurable HTTP server for dev/E2E
├─ docker-compose.yml                  # local development (base)
├─ docker-compose.test.yml             # test DB/Redis overrides
├─ docker-compose.e2e.yml              # adds mock-target, github-stub, fake LLM
├─ docker-compose.prod.yml             # production
├─ .env.example
├─ Makefile
└─ .github/workflows/{ci.yml,nightly.yml,deploy.yml}
```

## 2. Local development

### 2.1 Prerequisites
- Docker Desktop / Docker Engine 24+ with Compose v2
- Node.js 22 LTS + pnpm 9 (`corepack enable`)
- Python 3.12 + uv
- Optional: `make` (on Windows use Git Bash or run the raw commands shown in the README)

### 2.2 First run
```bash
cp .env.example .env                 # fill nothing for a basic run; defaults work locally
docker compose up -d postgres redis mailpit mock-target
cd apps/api && uv sync && uv run alembic upgrade head && uv run python -m app.scripts.seed
uv run uvicorn app.main:app --reload --port 8000          # terminal 1
uv run celery -A app.workers.celery_app worker -Q checks --pool threads --concurrency 16 -l info   # terminal 2
uv run celery -A app.workers.celery_app worker -Q webhooks,analysis,notifications,default -l info  # terminal 3
uv run celery -A app.workers.celery_app beat -l info      # terminal 4
cd apps/web && pnpm install && pnpm dev                   # terminal 5 → http://localhost:3000
```
Alternatively run everything in containers: `docker compose --profile app up --build`.

Local URLs: web `http://localhost:3000`, API `http://localhost:8000/api/v1/docs`, Mailpit `http://localhost:8025`, mock target `http://localhost:8081` (reachable from containers as `http://mock-target:8081`).

### 2.3 Docker Compose (development)

| Service | Image / build | Ports | Notes |
|---|---|---|---|
| `postgres` | `postgres:16-alpine` | 5432 | volume `pgdata`; `POSTGRES_USER/PASSWORD/DB` from `.env` |
| `redis` | `redis:7-alpine` | 6379 | `--appendonly no` in dev |
| `mailpit` | `axllent/mailpit` | 1025 (SMTP), 8025 (UI) | |
| `mock-target` | `infra/mock-target` | 8081 | `/ok`, `/slow?ms=`, `/status/{code}`, `/json`, admin `/__config` to change behaviour |
| `api` (profile `app`) | `apps/api` | 8000 | `uvicorn --reload` with bind mount |
| `worker-checks` (profile `app`) | `apps/api` | — | `celery ... -Q checks --pool threads` |
| `worker-core` (profile `app`) | `apps/api` | — | `celery ... -Q webhooks,analysis,notifications,default` |
| `beat` (profile `app`) | `apps/api` | — | single instance |
| `web` (profile `app`) | `apps/web` | 3000 | `pnpm dev` |

In development `CHECK_ALLOW_PRIVATE_TARGETS=true` so monitors can target `mock-target`.

### 2.4 GitHub Apps in development
1. Create two dev GitHub Apps ("StackWatch Core (dev-<name>)" and "StackWatch Code Access (dev-<name>)") with permissions from [09-GITHUB-INTEGRATION](09-GITHUB-INTEGRATION.md) §3.
2. Start a tunnel: `npx smee-client --url https://smee.io/<channel> --target http://localhost:8000/api/v1/webhooks/github` (and a second channel for `/github-code`). Use the smee URLs as webhook URLs.
3. Callback URL: `http://localhost:3000/api/v1/github/callback` (proxied by Next.js rewrites to the API).
4. Save private keys to `apps/api/.secrets/` (git-ignored) and set `GITHUB_*` variables in `.env`.

## 3. Production architecture (v1.0)

```mermaid
flowchart TB
    internet((Internet)) --> caddy
    gh((GitHub)) --> caddy
    subgraph VM["Application VM (4 vCPU / 8 GB, Ubuntu LTS)"]
      caddy[caddy :80/:443]
      web[web x1]
      api[api x1<br/>uvicorn 4 workers]
      wchecks[worker-checks x2<br/>threads x64]
      wcore[worker-core x1<br/>prefork x4]
      beat[beat x1]
      redis[(redis<br/>AOF on)]
      fw[[host firewall<br/>DOCKER-USER egress rules]]
    end
    db[(Managed PostgreSQL 16<br/>daily backups + PITR)]
    caddy --> web
    caddy --> api
    api --> db
    wchecks --> db
    wcore --> db
    api --> redis
    wchecks --> redis
    wcore --> redis
    beat --> redis
    wchecks -.egress filtered.-> fw
```

- One VM runs all application containers via `docker-compose.prod.yml` (`restart: unless-stopped`, resource limits per service, JSON log driver with rotation).
- **PostgreSQL:** managed service (e.g. any provider offering PG16 with automated backups and point-in-time recovery). Private network access only; TLS required (`sslmode=require`).
- **Redis:** container with AOF enabled on a persistent volume (losing it is tolerable but AOF avoids re-sending in-flight notifications).
- **Staging:** identical compose stack on a smaller VM with its own DB, GitHub Apps and secrets.
- **Logs:** container stdout (JSON) shipped by the host log agent to the chosen log service; retention 30 days.
- **Uptime of StackWatch itself:** monitored by an external, independent uptime service (do not monitor StackWatch with itself only).

## 4. Environment variables

All variables appear in `.env.example` with safe placeholders. **Never commit real values.**

### 4.1 Backend (`api`, workers, beat)

| Variable | Example (placeholder) | Required in prod | Description |
|---|---|---|---|
| `APP_ENV` | `development` | ✅ (`production`) | `development` \| `test` \| `production` |
| `PUBLIC_APP_URL` | `http://localhost:3000` | ✅ | Public origin of the web app; used for links, Origin checks, OAuth callback |
| `LOG_LEVEL` | `INFO` | | |
| `DATABASE_URL` | `postgresql+psycopg://stackwatch:stackwatch@localhost:5432/stackwatch` | ✅ | |
| `REDIS_URL` | `redis://localhost:6379/0` | ✅ | Rate limits, caches, locks |
| `CELERY_BROKER_URL` | `redis://localhost:6379/1` | ✅ | |
| `SECRET_KEY` | `change-me-to-64-random-chars` | ✅ | ≥ 32 bytes; HMAC signing |
| `ENCRYPTION_KEYS` | `<fernet-key-1>[,<fernet-key-0>]` | ✅ | Generate: `uv run python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` |
| `SESSION_COOKIE_SECURE` | `false` (dev) | ✅ (`true`) | |
| `SMTP_HOST` / `SMTP_PORT` | `localhost` / `1025` | ✅ | |
| `SMTP_USERNAME` / `SMTP_PASSWORD` | empty | ✅ | |
| `SMTP_USE_TLS` | `false` | ✅ (`true`) | STARTTLS |
| `EMAIL_FROM` | `StackWatch <noreply@stackwatch.example.com>` | ✅ | |
| `FEATURE_GITHUB` | `true` | | Enables GitHub routes |
| `FEATURE_CODE_SUGGESTIONS` | `true` | | Enables Code Access features |
| `GITHUB_API_BASE_URL` | `https://api.github.com` | | Overridden by stub in E2E |
| `GITHUB_WEB_BASE_URL` | `https://github.com` | | |
| `GITHUB_APP_ID`, `GITHUB_APP_SLUG`, `GITHUB_APP_CLIENT_ID`, `GITHUB_APP_CLIENT_SECRET` | `123456`, `stackwatch-core`, `Iv1.xxxx`, `change-me` | ✅ if GitHub | Core App |
| `GITHUB_APP_PRIVATE_KEY_PATH` | `/run/secrets/github_core.pem` | ✅ if GitHub | |
| `GITHUB_WEBHOOK_SECRET` / `GITHUB_WEBHOOK_SECRET_PREVIOUS` | `change-me` / empty | ✅ if GitHub | Previous only during rotation |
| `GITHUB_CODE_APP_ID`, `GITHUB_CODE_APP_SLUG`, `GITHUB_CODE_APP_CLIENT_ID`, `GITHUB_CODE_APP_CLIENT_SECRET`, `GITHUB_CODE_APP_PRIVATE_KEY_PATH`, `GITHUB_CODE_WEBHOOK_SECRET`, `GITHUB_CODE_WEBHOOK_SECRET_PREVIOUS` | … | ✅ if code suggestions | Code Access App |
| `LLM_PROVIDER` | `fake` | | `openai_compatible` \| `anthropic` \| `fake` \| empty (disabled). `fake` refused in production |
| `LLM_MODEL` | `your-model-id` | ✅ if AI | |
| `LLM_API_KEY` | empty | ✅ if AI | |
| `LLM_BASE_URL` | empty | | For OpenAI-compatible gateways |
| `LLM_TIMEOUT_SECONDS` | `60` | | |
| `LLM_MAX_OUTPUT_TOKENS` | `4000` | | |
| `AI_DAILY_ANALYSIS_LIMIT_PER_ORG` | `20` | | |
| `AI_DAILY_SUGGESTION_LIMIT_PER_ORG` | `10` | | |
| `CHECK_ALLOW_PRIVATE_TARGETS` | `true` (dev) | ✅ (`false`) | Refused as `true` in production |
| `CHECK_USER_AGENT` | `StackWatch-Monitor/1.0 (+https://stackwatch.example.com/bot)` | | |
| `RATE_LIMIT_ENABLED` | `true` | | `false` only in some tests |
| `SEED_USER_PASSWORD` | `change-me-locally` | | Dev seed only |

### 4.2 Frontend (`web`)

| Variable | Example | Description |
|---|---|---|
| `API_INTERNAL_URL` | `http://localhost:8000` (dev) / `http://api:8000` (containers) | Used by Next.js rewrites and server-side `auth/me` fetch |
| `NEXT_PUBLIC_APP_NAME` | `StackWatch` | Display name |
| `NEXT_PUBLIC_DOCS_URL` | `https://stackwatch.example.com/docs` | Help link |

No secret is ever exposed with the `NEXT_PUBLIC_` prefix.

### 4.3 Compose-only

`POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` (development/staging Postgres container), `CADDY_DOMAIN` (production domain), `IMAGE_TAG` (deployed image version).

## 5. CI/CD (GitHub Actions)

### 5.1 `ci.yml` — on every pull request and push to `main`
| Job | Steps |
|---|---|
| `api-lint` | `uv sync --frozen`; `ruff check`; `ruff format --check`; `mypy`; `lint-imports` (import-linter) |
| `api-test` | Services: postgres:16, redis:7; `alembic upgrade head`; `alembic check` (no pending model changes); `pytest -n auto --cov --cov-fail-under=80`; per-file critical coverage check; OpenAPI snapshot |
| `web-lint` | `pnpm install --frozen-lockfile`; `pnpm lint`; `pnpm typecheck`; `pnpm api:types:check` (generated types up to date) |
| `web-test` | `pnpm test` (Vitest) |
| `e2e-smoke` | Build images; `docker compose -f docker-compose.yml -f docker-compose.e2e.yml up -d`; `pnpm test:e2e --grep @smoke`; upload traces on failure |
| `security` | `gitleaks`; `pip-audit`; `pnpm audit --audit-level high`; Trivy on built images |
| `build` (main only) | Build and push `ghcr.io/<org>/stackwatch-web:<sha>` and `stackwatch-api:<sha>` |

Rules: required checks on `main`; workflows use minimal `permissions`, actions pinned to SHAs; no secrets available to PRs from forks.

### 5.2 `nightly.yml`
Full Playwright suite across browsers, Schemathesis fuzzing, real-LLM golden tests (non-blocking), dependency audit.

### 5.3 `deploy.yml` — manual (`workflow_dispatch`) or on release tag
1. Input: image tag (default: latest `main` SHA with green CI).
2. **Staging** job → environment `staging` → SSH to staging VM → run the deployment steps (§7) → smoke tests against staging.
3. **Production** job → environment `production` with **required reviewer approval** → same steps → post-deploy smoke check (`/api/v1/health/ready`, login page 200).

StackWatch's own deployments are never automatic to production; a human approves each one.

## 6. Production configuration details

### 6.1 Caddyfile (outline)
```
{$CADDY_DOMAIN} {
    encode zstd gzip
    header {
        Strict-Transport-Security "max-age=31536000; includeSubDomains"
        X-Content-Type-Options "nosniff"
        Referrer-Policy "strict-origin-when-cross-origin"
        Permissions-Policy "camera=(), microphone=(), geolocation=()"
        -Server
    }
    @webhooks path /api/v1/webhooks/*
    request_body @webhooks { max_size 25MB }
    @api_regular {
        path /api/*
        not path /api/v1/webhooks/*
    }
    request_body @api_regular { max_size 1MB }
    @api path /api/*
    reverse_proxy @api api:8000
    reverse_proxy web:3000
}
```
(The CSP header is set by Next.js because it needs a per-request nonce.)

### 6.2 Containers
- Images run as non-root (`uid 10001`), `read_only: true` with `tmpfs: /tmp`, `cap_drop: [ALL]`, `security_opt: no-new-privileges:true`.
- Healthchecks: api `GET /api/v1/health/ready`; web `GET /`; workers `celery inspect ping -d celery@$HOSTNAME` every 60 s.
- Resource limits (initial): api 1 CPU/1 GB, web 0.5 CPU/512 MB, worker-checks 1 CPU/1 GB each, worker-core 1 CPU/1.5 GB, beat 0.25 CPU/256 MB, redis 0.5 CPU/512 MB.

### 6.3 Secrets on the host
`/opt/stackwatch/.env` (mode 600, owned by deploy user) and `/opt/stackwatch/secrets/*.pem` (mode 400) mounted as Docker secrets. Populated from the CI environment secrets during provisioning, never committed.

### 6.4 Egress firewall for SSRF defense in depth
`infra/firewall/docker-user.sh` installs `DOCKER-USER` iptables rules on the host: allow established traffic; allow traffic from the app network to the managed Postgres address and the Redis container; **drop** traffic from the app network to `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `169.254.0.0/16`, `100.64.0.0/10`, `127.0.0.0/8` and the host's public IP; allow everything else outbound. Verified in the release checklist ([13-TESTING](13-TESTING.md) §8).

## 7. Deployment steps (executed by `deploy.yml` over SSH, also usable manually)

```bash
cd /opt/stackwatch
export IMAGE_TAG=<sha>
docker compose -f docker-compose.prod.yml pull
# 1. Database migrations (one-off container, must succeed before rollout)
docker compose -f docker-compose.prod.yml run --rm api alembic upgrade head
# 2. Roll out application containers
docker compose -f docker-compose.prod.yml up -d --remove-orphans web api worker-checks worker-core
# 3. Restart beat last (single instance)
docker compose -f docker-compose.prod.yml up -d beat
# 4. Verify
curl -fsS https://$CADDY_DOMAIN/api/v1/health/ready
docker compose -f docker-compose.prod.yml ps
```

- Migrations must be backward compatible with the previous release (expand/contract, [06-BACKEND-GUIDE](06-BACKEND-GUIDE.md) §12) so that a brief overlap of old and new containers is safe.
- **Rollback:** redeploy the previous `IMAGE_TAG` (step 2–4). Database rollbacks are not automatic; if a migration must be reverted, run `alembic downgrade <revision>` only after confirming the downgrade is non-destructive.
- Celery workers stop gracefully (`stop_grace_period: 60s`); `acks_late` ensures interrupted tasks are redelivered.

## 8. Backups and disaster recovery

| Item | Policy |
|---|---|
| PostgreSQL | Managed daily snapshots (14 days) + point-in-time recovery (7 days); monthly logical `pg_dump` (excluding `check_results`) stored encrypted off-site for 12 months |
| Redis | Not backed up (recoverable state) |
| Secrets | Stored in the CI secret store and a password manager vault of the operators |
| RPO / RTO | RPO ≤ 15 min (PITR); RTO ≤ 4 h (provision new VM from runbook, restore DB, deploy images) |
| Drill | Quarterly restore into staging; recorded in the ops log |

## 9. Scaling path (beyond v1.0)

1. Add `worker-checks` replicas (same VM, then second VM sharing DB/Redis).
2. Move Redis to a managed service.
3. Split web/api onto separate VMs behind a load balancer (sessions are DB-backed, so no sticky sessions needed).
4. Introduce multi-region check workers (queue per region).
5. Consider a container orchestrator (e.g. Kubernetes or a managed container platform) only when > 3 VMs are needed.

## 10. Operational runbook (short)

| Symptom | First steps |
|---|---|
| Checks late / queue growing | `redis-cli LLEN checks`; scale `worker-checks`; look for `checks.late` logs; check DB load |
| Webhooks failing | `github_webhook_deliveries` with status `failed`; verify secret; redeliver from GitHub App settings |
| AI analyses failing | Check `ai_analyses.error_code`; provider status; quota; `LLM_*` config |
| Emails not delivered | `notification_deliveries.last_error`; SMTP credentials; provider dashboard |
| DB disk growth | Verify `maintenance.manage_partitions` and `retention_cleanup` ran (logs), list partitions |
