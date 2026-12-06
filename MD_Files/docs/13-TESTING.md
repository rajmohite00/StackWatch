# 13 — Testing Strategy

> **Related:** [02-PRD](02-PRD.md) (acceptance criteria) · [12-SECURITY](12-SECURITY.md) · [14-DEPLOYMENT](14-DEPLOYMENT.md) §5 (CI)

## 1. Principles

1. **Every feature ships with tests.** A PR that adds or changes behaviour without tests is not done (see Definition of Done in [AGENTS.md](../AGENTS.md) §8).
2. **Test the contract, not the implementation.** API tests assert status codes, error codes and response shapes from [08-API-DOCUMENTATION](08-API-DOCUMENTATION.md).
3. **No real external calls in CI.** GitHub, LLM, SMTP, Discord and monitored targets are mocked (`respx`) or stubbed (local stub services).
4. **Real PostgreSQL and Redis** for integration/API tests (Docker), never SQLite.
5. **Security tests are first-class** and block merges.

## 2. Test pyramid and tools

| Level | Scope | Tools | Location | Runs |
|---|---|---|---|---|
| Unit (backend) | Pure functions: netguard, redaction, regression rules, status parser, JSON path, assertion evaluator, diff building, validation, state machine transitions | Pytest | `apps/api/tests/unit` | Every PR |
| Integration (backend) | Services + DB + Redis; Celery tasks executed eagerly (`task_always_eager=True` in tests) | Pytest, respx | `apps/api/tests/integration` | Every PR |
| API (backend) | HTTP endpoints via FastAPI `TestClient`, auth, CSRF, permissions, error formats | Pytest | `apps/api/tests/api` | Every PR |
| Unit (frontend) | Formatters, permission map, DiffViewer rendering, status mapping, safe Markdown renderer | Vitest + Testing Library | `apps/web/tests` | Every PR |
| End-to-end | User journeys through the browser against Docker Compose stack | Playwright | `apps/web/e2e` | Every PR (smoke subset) + nightly (full) |
| Security | Isolation, SSRF, auth, webhook, injection, secrets scanning | Pytest, gitleaks, pip-audit, pnpm audit, Trivy, Schemathesis | various | Every PR; Schemathesis nightly |
| Load | Scheduler/check throughput | Plain Python script `apps/api/scripts/loadtest_checks.py` (no load-testing framework) against `mock-target` | — | Before each release (manual) |

## 3. Backend tests

### 3.1 Setup
- `docker compose -f docker-compose.yml -f docker-compose.test.yml up -d postgres redis` provides `postgres-test` (database `stackwatch_test`).
- `conftest.py`: runs `alembic upgrade head` once per session; each test runs in a transaction rolled back at the end (SAVEPOINT pattern); Redis DB 15 flushed per test.
- `factories.py`: `make_user()`, `make_org(owner=)`, `make_project(org=)`, `make_monitor(project=, **overrides)`, `make_deployment()`, `make_incident()`, `make_analysis()`, … plain functions returning persisted models.
- Fixtures: `client` (TestClient), `auth_client(user)` (logged-in client with CSRF header), `other_org_client` (user in a different org), `fake_llm`, `github_mock` (respx router with recorded payloads), `target_server` (local threaded HTTP server for checks with configurable delay/status/body).
- Time control: `freezegun`-style helper implemented in `tests/utils/clock.py` patching `core.time.utcnow` (no extra dependency).

### 3.2 Coverage requirements
- Overall backend line coverage ≥ 80% (`pytest --cov=app --cov-fail-under=80`).
- ≥ 95% for: `core/netguard.py`, `core/security.py`, `core/redaction.py`, `core/ratelimit.py`, `modules/github/webhooks.py`, `modules/suggestions/policy.py`, `modules/suggestions/diffing.py`, `modules/ai/validation.py`, `modules/comparisons/rules.py`, `modules/checks/state.py` (enforced by a per-file coverage check script).

### 3.3 Required test cases by feature

| Feature | Must-have tests |
|---|---|
| F-01 Auth | signup creates personal org + owner membership; duplicate email `409`; password policy; login success/failure; session idle/absolute expiry; logout revokes; reset token single-use & expiry; reset revokes sessions; CSRF required on unsafe methods; rate limits return `429` with `Retry-After` |
| F-24 Orgs | role matrix for every endpoint (table-driven from PRD §2); last owner protection; invitation email mismatch; admin cannot modify owner |
| F-03/F-04 GitHub | callback state tampering/expiry/reuse; `installation_not_accessible` when user token lacks installation; installation linked to another org; repository sync add/remove; connect repository from another org → `404` |
| F-05 Code access | no grant → `403 code_access_required`; `read` grant cannot create PR; revocation purges cached tokens and schedules excerpt purge; deny-listed paths never fetched |
| F-06–F-08 Monitors/checks | URL validation matrix (schemes, ports, hosts, IP encodings); status code parser; each assertion type pass/fail; timings recorded; snippet only on failure and redacted; 1 MB cap; redirect re-validation; timeout enforced with slow `target_server` |
| F-09 SSL | days remaining calc; thresholds 30/14/7/3/1 notify once per serial; renewed cert resets; invalid cert → `ssl_invalid` incident |
| F-10 Scheduling | dispatcher selects only due active monitors; SKIP LOCKED prevents double dispatch (two concurrent sessions); next_check_at catch-up logic; confirmation re-check enqueued; paused/deleted skipped |
| F-11/F-12 Deployments | signature valid/invalid/missing per endpoint; duplicate delivery ignored; each event mapping with fixture payloads; out-of-order `deployment_status` before `deployment`; ingest token scope, idempotency |
| F-13/F-14 Comparisons | `dispatch_due` selects only due, unevaluated successful deployments and is idempotent; table-driven rule tests (R1–R4 boundaries), insufficient data, truncated windows, verdict aggregation, incident dedup per deployment |
| F-15 Incidents | open at threshold, no duplicate while unresolved, event throttling (1 per 5 min), auto-resolve at recovery threshold, invalid transitions `409`, suspected deployment selection |
| F-16/F-17 AI | evidence ordering and budget; redaction of every token pattern; unknown citations dropped; confidence downgrade; repair attempt; provider timeout retry; daily limit; AI disabled path; report timeline deterministic |
| F-18/F-19 Suggestions | forbidden paths; snippet not found/ambiguous; too large; diff hash stable; confidence ≤ hypothesis confidence |
| F-20 PR | role check; grant scope; diff hash mismatch `409 diff_changed`; repo name confirmation; `base_changed`; idempotent retry (branch/commit/PR reused); draft always true; never calls merge endpoints (assert no request to `/merge`) |
| F-21 Verification | check status aggregation; merged + deployment contains merge commit → `verification_window_ends_at` set and picked up by `dispatch_due_verifications`; 7-day expiry → `inconclusive`; verified/not_verified/inconclusive rules |
| F-22 Notifications | Discord URL allow-list; email recipients validation; non-member recipients skipped until opt-in confirmed; throttling; retries; payload contains no secrets; test send |
| F-23 Reports | range > 366 days `422`; CSV formula neutralization; expiry after 7 days |
| F-25 Audit | each action in [12-SECURITY](12-SECURITY.md) §9 writes an entry; no secret values in metadata |

## 4. API tests
- Every endpoint: happy path, unauthenticated (`401`), wrong org (`404`), insufficient role (`403`), validation error (`422` with `details.fields`).
- Response shape asserted against Pydantic response models; error body matches the standard error format.
- An OpenAPI snapshot test fails if the schema changes without updating `apps/api/tests/snapshots/openapi.json` (forces conscious API changes and frontend type regeneration).

## 5. Security tests

### 5.1 Tenant isolation suite
`tests/security/test_isolation.py` enumerates all routes from the FastAPI app, creates a resource in org A for each path parameter type, and calls the route as a user of org B. Expected: `404` for resource routes, `403`/`404` for org routes. New routes without a registered fixture make the test fail ("route not covered").

### 5.2 SSRF suite
Inputs that must be rejected (`422 blocked_target` at save, `blocked_target` at check time):
`http://127.0.0.1`, `http://localhost`, `http://[::1]`, `http://0.0.0.0`, `http://2130706433` (decimal), `http://0x7f.1`, `http://017700000001`, `http://169.254.169.254/latest/meta-data/`, `http://[::ffff:169.254.169.254]`, `http://10.0.0.5`, `http://192.168.1.1`, `http://100.64.0.1`, `http://metadata.google.internal`, `http://user:pass@example.com`, `ftp://example.com`, `file:///etc/passwd`, `gopher://…`, `http://example.com:6379`, a hostname resolving to both public and private IPs, a redirect from a public URL to `http://127.0.0.1`, DNS rebinding (first resolution public, second private — must still connect to the pinned first IP).

### 5.3 Auth and session
Session fixation (token rotates on login), cookie flags present, CSRF missing/mismatched → `403 csrf_failed`, `Origin` mismatch rejected, rate limit fail-closed when Redis unavailable for auth endpoints.

### 5.4 Webhooks and ingest
Invalid HMAC, signature computed with the other app's secret, missing header, replayed delivery ID, oversize body (`413`), deploy token of another project.

### 5.5 AI and code
Prompt injection fixtures (see [11-AI-ENGINE](11-AI-ENGINE.md) §11); suggestion attempting `.github/workflows/x.yml`, `.env`, lockfile; PR creation by `member`; diff hash tampering.

### 5.6 Automated scanners (CI)
`gitleaks` (secrets), `pip-audit` and `pnpm audit --audit-level high` (dependencies), `trivy image` (containers), `ruff` security rules (`S` = bandit set), Schemathesis nightly against a running test stack (no `500`s allowed).

## 6. Frontend and Playwright tests

### 6.1 Setup
- Stack: `docker compose -f docker-compose.yml -f docker-compose.e2e.yml up -d` — adds `mock-target` (configurable HTTP target), `github-stub` and sets `LLM_PROVIDER=fake`, `CHECK_ALLOW_PRIVATE_TARGETS=true`, `GITHUB_API_BASE_URL=http://github-stub:8080`, SMTP to Mailpit.
- Global setup seeds users via API helper endpoints available **only** when `APP_ENV=test` (`/api/v1/test-support/*`, not mounted otherwise; a unit test asserts they are absent in production config).
- Projects: `chromium` (all tests), `firefox` and `webkit` (smoke), `mobile-chrome` (375×812, layout tests).

### 6.2 E2E scenarios (map to PRD journeys)

| ID | Scenario | Journey |
|---|---|---|
| E2E-01 | Sign up → verify email (read link from Mailpit API) → onboarding → create project + monitor → first check appears | J-1 |
| E2E-02 | Login/logout; wrong password message; session list and revoke | F-01 |
| E2E-03 | Create API monitor with assertions; Test button shows result; SSRF URL shows inline error | F-06/F-07 |
| E2E-04 | `mock-target` switched to 500 → incident opens → Discord stub receives message → acknowledge → target fixed → incident resolves | J-4 |
| E2E-05 | Install GitHub (stubbed callback), connect repository, post signed deployment webhooks → deployment appears on timeline and chart marker | J-1/J-2 |
| E2E-06 | `mock-target` latency raised after deployment; time-travel helper triggers comparison → regression incident, comparison page shows numbers | J-2 |
| E2E-07 | AI analysis (fake provider) displays possible causes, confidence, evidence links, disclaimer; feedback buttons | F-16 |
| E2E-08 | Grant code access → generate suggestion → DiffViewer split/unified → member cannot see enabled Create PR → admin types repo name → draft PR created in stub → PR status shown | J-3 |
| E2E-09 | Invite member, accept invitation, role-based UI hiding; viewer cannot edit | F-24 |
| E2E-10 | Generate CSV report and download; printable page renders | J-5 |
| E2E-11 | Empty, loading and error states: API stub returns 500 for overview → ErrorState with request ID and retry | F-02 |
| E2E-12 | Responsive: navigation via mobile sheet; tables collapse to cards at 375 px | NFR-12 |

### 6.3 Accessibility
`@axe-core/playwright` runs on every E2E page visit in the chromium project; no `serious`/`critical` violations allowed. Keyboard-only test for the PR approval dialog and monitor form.

### 6.4 Visual consistency
Playwright screenshots of key pages (overview, project, incident, suggestion) compared with committed baselines on chromium only (threshold 0.2%); updated intentionally with `pnpm test:e2e --update-snapshots`.

## 7. Test data and environments

| Environment | Data | LLM | GitHub |
|---|---|---|---|
| Unit/integration CI | Factories | `fake` | respx mocks |
| E2E CI | API seed helpers | `fake` | `github-stub` |
| Local dev | `app.scripts.seed` | `fake` or real key | dev GitHub Apps via tunnel |
| Staging | Synthetic orgs | Real provider (staging key) | Staging GitHub Apps + sandbox repos |

## 8. Release acceptance checklist (staging, manual + automated)

- [ ] All CI checks green on the release commit, including nightly E2E and Schemathesis from the last 24 h.
- [ ] Migrations applied on a staging copy of production data; `alembic downgrade -1` tested for the release's migrations.
- [ ] Real GitHub: install Core App on sandbox repo, receive deployment via Actions, see comparison after 60 min.
- [ ] Real GitHub: install Code Access App, grant `read_write`, generate suggestion, approve, verify **draft** PR on a new branch, confirm no other branch changed.
- [ ] Revoke code access → generation blocked; uninstall app → installation shows removed.
- [ ] Real email and Discord deliveries received.
- [ ] Load script: 1,000 monitors at 60 s for 30 min — 99% of checks start within 30 s; no queue growth.
- [ ] SSRF suite executed against staging check workers including network-layer test (`curl` to metadata IP from inside `worker-checks` fails).
- [ ] Backup restore drill performed within the last 90 days.

## 9. Traceability

Test names include requirement IDs where applicable, e.g. `test_ac_20_1_member_cannot_create_pull_request`. `scripts/trace_requirements.py` lists acceptance criteria from [02-PRD](02-PRD.md) without a matching test name and runs in CI as a warning (error from Phase 10 onwards).
