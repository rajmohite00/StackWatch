# AGENTS.md — Instructions for AI coding agents

This file is the **canonical rulebook** for any AI coding agent (and human contributor) working on StackWatch. Tool-specific files (e.g. [CLAUDE.md](CLAUDE.md)) add workflow notes but never override these rules. If a doc in `docs/` conflicts with this file, stop and report the conflict instead of guessing.

## 1. What StackWatch is

An AI-assisted deployment intelligence and application monitoring SaaS: synthetic HTTP/API/SSL monitoring, GitHub deployment correlation with before/after regression detection, incident management, and evidence-based AI analysis with optional, approval-only code suggestions and draft Pull Requests. Read [docs/01-PROJECT-OVERVIEW.md](docs/01-PROJECT-OVERVIEW.md) first.

## 2. Reading order before writing code

1. [docs/01-PROJECT-OVERVIEW.md](docs/01-PROJECT-OVERVIEW.md) — product, boundaries, glossary
2. [docs/15-ROADMAP.md](docs/15-ROADMAP.md) — find the **current phase**; only build what that phase lists
3. [docs/02-PRD.md](docs/02-PRD.md) — requirements and acceptance criteria for the features of that phase
4. [docs/04-SYSTEM-ARCHITECTURE.md](docs/04-SYSTEM-ARCHITECTURE.md) — components and boundaries
5. The guides relevant to the task: frontend [05](docs/05-FRONTEND-GUIDE.md), backend [06](docs/06-BACKEND-GUIDE.md), database [07](docs/07-DATABASE-SCHEMA.md), API [08](docs/08-API-DOCUMENTATION.md), GitHub [09](docs/09-GITHUB-INTEGRATION.md), monitoring [10](docs/10-MONITORING-ENGINE.md), AI [11](docs/11-AI-ENGINE.md)
6. Always: [docs/12-SECURITY.md](docs/12-SECURITY.md) and [docs/13-TESTING.md](docs/13-TESTING.md)

## 3. Non-negotiable product and security rules

1. **Never modify a user's repository automatically.** No code path may write to GitHub except `suggestions.create_pull_request`, which runs only after an approval record exists.
2. **Never push code or create a Pull Request without explicit approval** by an `owner`/`admin` of the exact diff (`diff_sha256` match + typed repository name). PRs are always **drafts** on a **new** `stackwatch/suggestion-*` branch. Never merge, never push to existing branches, never enable auto-merge.
3. **Minimum GitHub permissions.** The Core App is read-only. Source access uses the separate Code Access App **and** an in-app grant. Do not add GitHub permissions without updating [09-GITHUB-INTEGRATION](docs/09-GITHUB-INTEGRATION.md) §3 and getting human sign-off.
4. **Never expose secrets.** GitHub tokens, API keys, session tokens, monitor headers/bodies, webhook URLs: never in API responses, logs, error messages, audit metadata, AI prompts or the frontend bundle.
5. **AI must be evidence-based.** Every AI claim cites evidence IDs; server-side validation is mandatory; UI language is "possible cause", never "root cause found".
6. **Never deploy a change automatically** — neither user changes nor StackWatch's own production releases (manual approval in CD).
7. **Isolate organizations.** Every query on tenant data is scoped through membership; foreign resources return `404`. Add every new route to the isolation test suite.
8. **Prevent SSRF.** Every request to a user-supplied URL goes through `app/core/netguard.py` and `safe_target_client()`. Never call `httpx.get(user_url)` directly.
9. **Rate limits, timeouts, webhook signature verification and audit logs** are required for every relevant feature (see [12-SECURITY](docs/12-SECURITY.md) §6, §7, §9).
10. The model used by the AI engine has **no tools** with side effects.

## 4. Architecture rules

- Modular monolith. Backend in `apps/api` (FastAPI + Celery, shared code), frontend in `apps/web` (Next.js). The frontend talks to the backend **only** through `/api/v1` via `apps/web/lib/api/client.ts`.
- Backend modules live in `apps/api/app/modules/<module>/` with `models.py`, `schemas.py`, `router.py`, `service.py`, `tasks.py`. Routers are thin; business logic lives in services. Cross-module calls go through `service.py` only; dependency directions in [04-SYSTEM-ARCHITECTURE](docs/04-SYSTEM-ARCHITECTURE.md) §4 (enforced by import-linter).
- Slow or external work (checks, GitHub, LLM, email, Discord, reports) runs in Celery tasks; enqueue after commit; tasks take IDs only and are idempotent.
- Synchronous SQLAlchemy 2.0 everywhere (route handlers are `def`, not `async def`).

## 5. Naming conventions

| Area | Convention | Example |
|---|---|---|
| Python modules, functions, variables | `snake_case` | `run_check`, `build_evidence_bundle` |
| Python classes, Pydantic schemas | `PascalCase`; schemas end in `Create`/`Update`/`Read` | `MonitorCreate` |
| SQLAlchemy models / tables | Singular class, plural table | `Monitor` → `monitors` |
| DB columns | `snake_case`, FKs `<entity>_id`, timestamps `*_at` | `deployment_id`, `opened_at` |
| Celery tasks | `<module>.<verb_object>` | `checks.run_check` |
| API paths | `/api/v1/` + plural kebab-case nouns | `/notification-channels/{channel_id}` |
| JSON fields | `snake_case` | `next_cursor` |
| Error codes | `snake_case`, stable | `code_access_required` |
| Audit actions | `<entity>.<past_tense_verb>` | `pull_request.created` |
| Log events | `<module>.<event>` | `incident.opened` |
| TS/React files | `kebab-case.tsx`; components `PascalCase`; hooks `useXxx` | `status-badge.tsx` → `StatusBadge` |
| Env vars | `UPPER_SNAKE_CASE`; browser-exposed only with `NEXT_PUBLIC_` | `LLM_PROVIDER` |
| Alembic files | `YYYYMMDD_HHMM_<slug>.py` | `20261206_1400_add_monitors.py` |
| Branches (StackWatch repo) | `feat/…`, `fix/…`, `docs/…`, `chore/…` | `feat/monitor-assertions` |
| Commits | Conventional Commits | `feat(monitors): add json_path_equals assertion` |

## 6. Dependencies

Use only technologies listed in [docs/03-TECH-STACK.md](docs/03-TECH-STACK.md). Adding a dependency requires updating that file in the same change with purpose, alternatives and justification. Never add an LLM framework (LangChain etc.), an alternative ORM, or a global state library.

## 7. Database migrations

Follow [docs/06-BACKEND-GUIDE.md](docs/06-BACKEND-GUIDE.md) §12: migration in the same change as the model; review autogenerated output; never edit merged migrations; expand/contract for breaking changes; concurrent index creation on large tables; `downgrade()` implemented or explicitly refused with explanation.

## 8. Definition of Done (every change)

- [ ] Implements only what the current roadmap phase and PRD require; no speculative features.
- [ ] Backend: unit/integration/API tests per [13-TESTING](docs/13-TESTING.md) §3.3, including permission, isolation and validation cases. Frontend: loading, empty and error states implemented; Playwright scenario updated when a journey changes.
- [ ] `make lint`, `make typecheck`, `make test` pass locally; CI green.
- [ ] API changes reflected in [08-API-DOCUMENTATION](docs/08-API-DOCUMENTATION.md), the OpenAPI snapshot updated and frontend types regenerated (`pnpm api:types`).
- [ ] Schema changes reflected in [07-DATABASE-SCHEMA](docs/07-DATABASE-SCHEMA.md) with a migration.
- [ ] Security checklist ([12-SECURITY](docs/12-SECURITY.md) §13) reviewed.
- [ ] No secrets, real credentials or personal data committed; `.env.example` updated for new variables (placeholders only) and [14-DEPLOYMENT](docs/14-DEPLOYMENT.md) §4 updated.
- [ ] Docs updated when behaviour differs from them — docs and code must not drift.

## 9. Error handling and logging

- Raise `AppError` subclasses with stable codes; never return raw exception text. Standard error body in [08-API-DOCUMENTATION](docs/08-API-DOCUMENTATION.md) §4.
- Log with `structlog`, event names `<module>.<event>`, include IDs, never secrets/bodies/code/prompts.

## 10. Working agreements for agents

- Work phase by phase; finish the phase checklist before starting the next one.
- Prefer small, reviewable changes (one feature slice per PR: migration + service + API + tests + UI).
- Do not invent endpoints, tables or env vars that are not documented — add them to the docs first (in the same change) if truly needed.
- When requirements are ambiguous or docs conflict, stop and ask the human maintainer; record the decision in the relevant doc.
- Never run destructive commands against non-local databases; never use real customer data in tests.
- Never commit generated secrets, private keys or `.env` files.

## 11. Common commands

```bash
make dev            # docker compose --profile app up --build
make lint           # ruff + mypy + import-linter + eslint
make typecheck      # mypy + tsc
make test           # pytest + vitest
make e2e            # Playwright against the e2e compose stack
make migrate        # alembic upgrade head
make migration m="add_monitors"   # alembic revision --autogenerate
make seed           # development seed data
make api-types      # regenerate apps/web/lib/api/schema.d.ts
```
Raw equivalents are listed in [README.md](README.md#development-commands).
