# CLAUDE.md

Guidance for Claude Code when working in the StackWatch repository.

**The canonical rules are in [AGENTS.md](AGENTS.md) and are imported below. This file only adds Claude-specific workflow notes; it never relaxes those rules.**

@AGENTS.md

---

## Claude-specific workflow

### Before starting a task
1. Identify the current roadmap phase in [docs/15-ROADMAP.md](docs/15-ROADMAP.md) and the feature IDs (`F-xx`) involved.
2. Read the PRD section for those features ([docs/02-PRD.md](docs/02-PRD.md) §4) and the acceptance criteria (`AC-xx.y`).
3. Read only the guides relevant to the task (see AGENTS.md §2) plus [docs/12-SECURITY.md](docs/12-SECURITY.md).
4. For multi-step work, write a short plan listing: migrations, services, endpoints, tasks, UI pages, tests.

### While implementing
- Build vertical slices: migration → model → service → router/schemas → tests → frontend → E2E.
- Reuse `app/core` helpers (`netguard`, `redaction`, `crypto`, `ratelimit`, `deps` loaders, `audit.record`) instead of re-implementing them.
- Name tests after acceptance criteria where possible (`test_ac_20_1_member_cannot_create_pull_request`).
- After changing API schemas: update the OpenAPI snapshot and run `pnpm api:types`.
- Keep docs in sync in the same change when behaviour or contracts change.

### Things Claude must never do in this repository
- Generate code that writes to GitHub outside `suggestions.create_pull_request`, or that merges/pushes to existing branches.
- Call user-supplied URLs without `safe_target_client()`.
- Add dependencies not listed in [docs/03-TECH-STACK.md](docs/03-TECH-STACK.md) without updating it.
- Put real secrets in code, tests, fixtures, `.env.example` or docs (use obvious placeholders like `change-me`).
- Mark a phase complete without every checklist item verified by actually running the tests.

### Verifying work
Run the relevant subset first, then the full suite before declaring done:
```bash
cd apps/api && uv run pytest tests/unit tests/integration -q
cd apps/api && uv run pytest -q --cov=app --cov-fail-under=80
cd apps/web && pnpm lint && pnpm typecheck && pnpm test
make e2e   # when a user journey changed
```
Report test results honestly, including failures and skipped steps.

### When unsure
Stop and ask. Ambiguities, conflicting docs, or anything touching GitHub write access, authentication, tenant isolation, SSRF or AI evidence rules require a human decision, recorded in the relevant doc.
