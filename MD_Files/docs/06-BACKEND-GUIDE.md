# 06 — Backend Guide

> **App:** `apps/api` (Python 3.12, FastAPI, SQLAlchemy 2.0 sync, Alembic, Pydantic v2, Celery)
> **Related:** [04-SYSTEM-ARCHITECTURE](04-SYSTEM-ARCHITECTURE.md) · [07-DATABASE-SCHEMA](07-DATABASE-SCHEMA.md) · [08-API-DOCUMENTATION](08-API-DOCUMENTATION.md) · [12-SECURITY](12-SECURITY.md) · [13-TESTING](13-TESTING.md)

## 1. Goals

- One codebase serving the API and all background workers.
- Clear module boundaries so a beginner can find where something lives.
- Security controls (authorization, SSRF guard, redaction, audit) implemented **once** in `app/core` or a dedicated module and reused everywhere.

## 2. Folder structure

```
apps/api/
├─ pyproject.toml / uv.lock
├─ alembic.ini
├─ alembic/
│  ├─ env.py
│  └─ versions/                       # YYYYMMDD_HHMM_<slug>.py
├─ app/
│  ├─ main.py                         # create_app(): routers, middleware, exception handlers
│  ├─ core/
│  │  ├─ config.py                    # Settings (pydantic-settings), validated at startup
│  │  ├─ db.py                        # engine, SessionLocal, get_db dependency, Base, mixins
│  │  ├─ errors.py                    # AppError hierarchy + handlers
│  │  ├─ logging.py                   # structlog config, redaction processor
│  │  ├─ security.py                  # password hashing, token generation/hashing, CSRF
│  │  ├─ crypto.py                    # MultiFernet encrypt/decrypt helpers
│  │  ├─ netguard.py                  # SSRF-safe URL validation, DNS resolution, IP checks
│  │  ├─ http_client.py               # httpx clients: safe_target_client(), external_client()
│  │  ├─ ratelimit.py                 # Redis sliding-window limiter + FastAPI dependency
│  │  ├─ redaction.py                 # secret/PII redaction for logs, snippets and AI
│  │  ├─ pagination.py                # cursor encode/decode, Page[T] schema
│  │  ├─ deps.py                      # get_current_user, require_org_role, load_* helpers
│  │  └─ time.py                      # utcnow(), parsing helpers
│  ├─ modules/
│  │  ├─ auth/                        # signup, login, sessions, email verification, reset
│  │  ├─ users/
│  │  ├─ organizations/               # orgs, memberships, invitations
│  │  ├─ projects/                    # projects, deploy tokens, project summary
│  │  ├─ github/                      # apps, installations, repositories, webhooks, client, code access grants
│  │  ├─ monitors/                    # monitor CRUD, validation, assertions
│  │  ├─ checks/                      # check execution, results, rollups, SSL checks, metrics
│  │  ├─ deployments/                 # deployments, ingest API
│  │  ├─ comparisons/                 # before/after, regression detection
│  │  ├─ incidents/                   # incidents, events, notes, dedup
│  │  ├─ ai/                          # evidence, prompts, providers, analyses, reports
│  │  ├─ suggestions/                 # code suggestions, diff building, PR proposals, verification
│  │  ├─ notifications/               # channels, deliveries, email, discord, templates
│  │  ├─ reports/                     # report generation and download
│  │  ├─ audit/                       # audit log writer + query API
│  │  └─ meta/                        # health, meta, feature flags
│  └─ workers/
│     ├─ celery_app.py                # Celery() config, queues, routes, beat schedule
│     └─ tasks.py                     # imports module tasks so Celery autodiscovers them
└─ tests/
   ├─ conftest.py, factories.py
   ├─ unit/<module>/...
   ├─ integration/<module>/...
   └─ api/<module>/...
```

Each module contains the following files (create only those needed):

| File | Contents |
|---|---|
| `models.py` | SQLAlchemy models owned by the module |
| `schemas.py` | Pydantic request/response models (`XxxCreate`, `XxxUpdate`, `XxxRead`) |
| `router.py` | FastAPI `APIRouter`; thin: parse input, call service, return schema |
| `service.py` | Business logic; transaction boundaries; the module's **public interface** |
| `queries.py` | Read-only query helpers (optional, for complex reads) |
| `tasks.py` | Celery tasks; thin wrappers that open a session and call the service |
| `constants.py` / `enums.py` | Module enums (mirrored in DB enums) |

## 3. Module boundary rules

1. A module may import another module's `service.py`, `schemas.py` and `enums.py` only — never its `models.py` directly for writes, never its `router.py` or `tasks.py` internals. (Reading another module's model inside a `queries.py` join is allowed.)
2. Allowed dependency directions are shown in [04-SYSTEM-ARCHITECTURE](04-SYSTEM-ARCHITECTURE.md) §4. Cycles are forbidden; `import-linter` contracts in CI enforce this (`.importlinter` config in `apps/api`).
3. Cross-module side effects after commit use Celery tasks (e.g. `incidents.service.open_incident()` registers `notifications.tasks.deliver_for_event` and `ai.tasks.run_analysis` to be enqueued after commit via `core.db.after_commit(...)`).
4. Routers never contain SQL or business rules.

## 4. Configuration

`app/core/config.py` defines `Settings(BaseSettings)` with the variables listed in [14-DEPLOYMENT](14-DEPLOYMENT.md) §4. Rules:
- Read once at startup (`get_settings()` cached).
- In `APP_ENV=production`, startup fails if: `SECRET_KEY` shorter than 32 bytes, `ENCRYPTION_KEYS` missing, `CHECK_ALLOW_PRIVATE_TARGETS=true`, `LLM_PROVIDER=fake`, cookies not `Secure`, or GitHub secrets missing while `FEATURE_GITHUB=true`.
- Secrets are typed `SecretStr` so they are never printed.

## 5. Database access

- `SessionLocal = sessionmaker(engine, expire_on_commit=False)`; FastAPI dependency `get_db()` yields a session and commits on success / rolls back on exception (unit of work per request).
- Celery tasks use `with session_scope() as db:` from `core/db.py`.
- Base mixins: `UUIDPrimaryKeyMixin` (`id UUID default gen_random_uuid()`), `TimestampMixin` (`created_at`, `updated_at`), `SoftDeleteMixin` (`deleted_at`).
- **Every query on organization-owned data must filter by `organization_id`** (directly or via a join to a parent that has it). Use the helpers in `core/deps.py` (`load_project_for_user`, `load_monitor_for_user`, …) that return `404` when the resource does not exist **or** the user is not a member.
- Use `select()` style (SQLAlchemy 2.0). No lazy loading in API responses: use `selectinload`/`joinedload` explicitly (`lazy="raise"` on relationships to catch mistakes).
- Long transactions are forbidden in workers around network calls: read → close transaction → network call → new transaction to write.

## 6. Authentication and authorization

### 6.1 Sessions
- Login verifies the Argon2id hash, creates `user_sessions` row with `token_hash = SHA-256(token)` and returns cookie `sw_session=<random 32-byte token, base64url>` (`HttpOnly; Secure; SameSite=Lax; Path=/`).
- `get_current_user` dependency: read cookie → hash → look up non-revoked, non-expired session → check idle timeout (7 days) → update `last_seen_at` at most once per 5 minutes → return user. Failure → `401 unauthenticated`.
- Session token rotates on login and password change. Logout revokes the session row.

### 6.2 CSRF
- Double-submit: `sw_csrf` cookie (not HttpOnly, random) set on login and on `GET /auth/csrf`; unsafe methods (`POST`, `PUT`, `PATCH`, `DELETE`) require header `X-CSRF-Token` equal to the cookie value, compared in constant time. Exempt: `/api/v1/webhooks/*`, `/api/v1/ingest/*` (they don't use cookies), `/api/v1/auth/login`, `/api/v1/auth/signup`, `/api/v1/auth/forgot-password`, `/api/v1/auth/reset-password`, `/api/v1/auth/verify-email`, `/api/v1/notification-recipients/confirm` (pre-session; protected by SameSite + rate limits + `Origin` header check).
- All unsafe requests must also pass an `Origin`/`Referer` check against `PUBLIC_APP_URL`.

### 6.3 Authorization
- Roles: `owner > admin > member > viewer` (see [02-PRD](02-PRD.md) §2).
- Dependencies: `require_org_role(min_role)` for org-scoped routes; resource loaders (`load_<resource>_for_user(id, min_role)`) join `memberships` and check role in one query.
- Resources of another organization → `404 not_found`. Insufficient role in the same organization → `403 forbidden`.
- Special checks implemented in services (not only routes): code access grant scope, PR approval role, owner protection, limits.

### 6.4 Machine authentication
- **GitHub webhooks:** HMAC verification (see [09-GITHUB-INTEGRATION](09-GITHUB-INTEGRATION.md) §6).
- **Deploy tokens:** `Authorization: Bearer swd_<prefix>_<secret>`. Lookup by prefix, compare SHA-256 of the full token in constant time, check not revoked. A deploy token can only create deployments for its own project.

## 7. Services (public functions by module)

| Module | Key service functions |
|---|---|
| `auth` | `signup()`, `login()`, `logout()`, `verify_email()`, `request_password_reset()`, `reset_password()`, `list_sessions()`, `revoke_session()` |
| `organizations` | `create_organization()`, `create_personal_organization()`, `list_for_user()`, `update()`, `invite_member()`, `accept_invitation()`, `change_role()`, `remove_member()`, `transfer_ownership()`, `delete_organization()` |
| `projects` | `create_project()`, `update_project()`, `delete_project()`, `get_summary()`, `create_deploy_token()`, `revoke_deploy_token()` |
| `github` | `build_install_url()`, `handle_callback()`, `sync_installation()`, `list_repositories()`, `connect_repository()`, `disconnect_repository()`, `grant_code_access()`, `revoke_code_access()`, `store_webhook_delivery()`, `process_webhook()`, `get_installation_token()` (internal), `GitHubClient` |
| `monitors` | `create_monitor()`, `update_monitor()`, `delete_monitor()`, `pause()`, `resume()`, `test_configuration()` |
| `checks` | `dispatch_due_checks()`, `run_check()`, `dispatch_ssl_due()`, `run_ssl_check()`, `rollup_hour()`, `get_metrics()`, `list_checks()`, `compute_uptime()` |
| `deployments` | `upsert_from_github()`, `ingest_from_api()`, `list_deployments()`, `get_deployment()` |
| `comparisons` | `dispatch_due()`, `evaluate_deployment()`, `compute_window_stats()`, `classify()`, `get_baseline()` |
| `incidents` | `open_or_update()`, `acknowledge()`, `resolve()`, `add_note()`, `add_event()`, `find_suspected_deployment()` |
| `ai` | `request_analysis()`, `run_analysis()`, `build_evidence_bundle()`, `render_incident_report()`, `record_feedback()` |
| `suggestions` | `request_suggestion()`, `generate()`, `build_diff()`, `reject()`, `approve_and_request_pr()`, `create_pull_request()`, `dispatch_due_verifications()`, `verify_fix()` |
| `notifications` | `create_channel()`, `update_channel()`, `send_test()`, `enqueue_for_event()`, `deliver()` |
| `reports` | `request_report()`, `generate()`, `get_download()` |
| `audit` | `record(db, actor, action, target, metadata, request_ctx)`, `list_entries()` |

## 8. Error handling standard

- Domain errors subclass `AppError(status_code, code, message, details=None)`, e.g. `NotFound`, `Forbidden`, `ValidationFailed`, `Conflict`, `LimitReached`, `RateLimited`, `ExternalServiceError`.
- Global exception handlers convert:
  - `AppError` → its status and the standard body.
  - FastAPI `RequestValidationError` → `422 validation_error` with `details.fields = [{field, message}]`.
  - Unexpected exceptions → `500 internal_error`, message "Something went wrong.", logged with stack trace and request ID. Never leak exception text to clients.
- Error codes are `snake_case` and stable; the full list is in [08-API-DOCUMENTATION](08-API-DOCUMENTATION.md) §4.
- External call failures (GitHub, LLM, SMTP, Discord) are caught at the client boundary and converted to `ExternalServiceError` with a sanitized message; raw responses are logged at `debug` level only after redaction.

## 9. Celery task standard

```python
@celery_app.task(name="checks.run_check", queue="checks", soft_time_limit=40, time_limit=45)
def run_check(monitor_id: str, scheduled_at: str, attempt: int = 1) -> None:
    with session_scope() as db:
        checks_service.run_check(db, UUID(monitor_id), parse_dt(scheduled_at), attempt)
```

- Names: `<module>.<verb_object>`. Arguments: JSON primitives only (IDs as strings).
- Idempotency: use natural keys / unique constraints (e.g. `deployment_comparisons (deployment_id, monitor_id, phase)`), status checks ("if already completed, return") and Redis locks for single-flight work (`lock:pr:<suggestion_id>`).
- Retries: `autoretry_for=(ExternalServiceError,)`, `retry_backoff=True`, `retry_jitter=True`, `max_retries` per [04-SYSTEM-ARCHITECTURE](04-SYSTEM-ARCHITECTURE.md) §5.
- Every task logs `task.started` and `task.finished` (with duration) or `task.failed`.

## 10. Logging standard

- `structlog` JSON output to stdout. Levels: `debug` (dev only), `info` (business events: `monitor.created`, `incident.opened`), `warning` (recoverable issues: retry, validation warning from AI), `error` (failed task after retries, unexpected exceptions).
- Event names: `<module>.<event>` in snake_case.
- A redaction processor removes keys matching `password|secret|token|authorization|cookie|api_key|private_key` and masks values that look like tokens (`ghs_`, `ghp_`, `github_pat_`, `sk-`, `swd_`, JWTs).
- Never log: request bodies of auth endpoints, monitor headers/bodies, response snippets, source code, prompts or LLM outputs (store those in the DB with access control instead; log only IDs and sizes).

## 11. Business logic highlights

- **Monitor state machine** and incident rules: [10-MONITORING-ENGINE](10-MONITORING-ENGINE.md) §6.
- **Regression detection:** [10-MONITORING-ENGINE](10-MONITORING-ENGINE.md) §9.
- **Evidence and AI validation:** [11-AI-ENGINE](11-AI-ENGINE.md).
- **Suspected deployment:** latest deployment of the project with `status=success` and `finished_at` within 24 h before `incident.opened_at`; stored on the incident as `deployment_id` with event `deployment_correlated`.
- **Limits:** checked in services before insert (`SELECT count(*)` within the transaction; acceptable race margin of 1 at our scale), raising `LimitReached`.
- **Deletion:** projects and monitors are soft-deleted (`deleted_at`); a daily maintenance job hard-deletes soft-deleted rows older than 30 days, cascading to child data. Organization deletion requires typed confirmation and is processed by a task.

## 12. Database migration rules

1. Every schema change is an Alembic migration in the same PR as the model change. Generate with `uv run alembic revision --autogenerate -m "<slug>"`, then **review and edit by hand**.
2. File naming: `YYYYMMDD_HHMM_<short_slug>.py`; one logical change per migration.
3. Never edit a migration that has been merged to `main`. Fix forward with a new migration.
4. Every migration implements `downgrade()` unless it is data-destructive; then `downgrade()` raises with an explanation and the PR description says so.
5. **Expand/contract** for breaking changes: (1) add new column/table, deploy code writing both; (2) backfill in a separate migration or task; (3) switch reads; (4) remove old column in a later release.
6. Adding `NOT NULL` columns to large tables: add nullable → backfill in batches → add constraint `NOT VALID` → `VALIDATE CONSTRAINT`.
7. Create indexes on large tables with `op.create_index(..., postgresql_concurrently=True)` inside an `autocommit_block()`.
8. Migrations never import application models (copy table definitions with `sa.table()` when data migration is needed).
9. Migrations run as a separate step before new application containers start (`alembic upgrade head` job; see [14-DEPLOYMENT](14-DEPLOYMENT.md) §7). The app checks at startup that the DB is at `head` and refuses to start otherwise in production.
10. PostgreSQL enums are created via `sa.Enum(..., name="...")`; adding a value uses `ALTER TYPE ... ADD VALUE` in its own migration.
11. Partitions of `check_results` are created by the maintenance task, not by migrations (the migration creates the parent table and the first 8 daily partitions).

## 13. API versioning

- All routes are mounted under `/api/v1`. The version changes only for breaking changes (removing fields, changing types or semantics, removing endpoints).
- Additive changes (new endpoints, new optional fields, new enum values documented as extensible) are allowed in `v1`. Clients must ignore unknown fields.
- When `v2` is introduced, `v1` remains for at least 6 months, responses include `Deprecation: true` and `Sunset: <date>` headers, and the change is announced in release notes.
- Webhook and ingest endpoints are versioned the same way.

## 14. Coding conventions

- Ruff (format + lint, line length 100), mypy strict for `core` and services.
- Names: modules/functions/variables `snake_case`, classes `PascalCase`, constants `UPPER_SNAKE_CASE`. Pydantic schemas end with `Create`, `Update`, `Read`, `List`; SQLAlchemy models are singular (`Monitor`) mapped to plural tables (`monitors`).
- Type hints everywhere; no bare `except:`; use `utcnow()` from `core/time.py` (never `datetime.now()` without tz).
- Each public service function has a docstring explaining permission assumptions ("caller has verified membership ≥ member").
