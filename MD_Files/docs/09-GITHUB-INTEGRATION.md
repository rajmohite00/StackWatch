# 09 — GitHub Integration

> **Module:** `apps/api/app/modules/github`, `.../suggestions`
> **Related:** [02-PRD](02-PRD.md) F-03, F-04, F-05, F-11, F-20, F-21 · [08-API-DOCUMENTATION](08-API-DOCUMENTATION.md) §5.6 · [11-AI-ENGINE](11-AI-ENGINE.md) · [12-SECURITY](12-SECURITY.md)

## 1. Design summary

StackWatch uses **two GitHub Apps** so that read-only deployment intelligence and source-code access are separately installed, separately permissioned and separately revocable:

| | **StackWatch Core** (`app_kind = core`) | **StackWatch Code Access** (`app_kind = code_access`) |
|---|---|---|
| Purpose | Deployments, workflow runs, installation/repository sync | Read selected files and diffs for AI analysis; create branches and draft PRs after approval; read PR checks for verification |
| Required? | Required for GitHub features | Optional |
| Can read code? | **No** | Yes (only when an in-app grant exists) |
| Can write? | **No** | Yes — new branches and draft PRs only, after explicit approval |
| Webhook endpoint | `/api/v1/webhooks/github` | `/api/v1/webhooks/github-code` |

Why two apps? GitHub App permissions are defined per app, not per installation. A single app with `contents: write` would force every user to grant write access just to see deployments. Two apps keep the default footprint minimal (product rule: *start with minimum permissions; source access optional and separately authorized*).

On top of the GitHub installation, a StackWatch **code access grant** (per project, scope `read` or `read_write`) is required before any file is read or any PR is created. Installing the Code Access App alone does nothing.

## 2. App registration (one-time, by StackWatch operators)

Register both apps under the StackWatch GitHub organization (separate apps for development, staging and production environments):

| Setting | Core App | Code Access App |
|---|---|---|
| Homepage URL | `PUBLIC_APP_URL` | `PUBLIC_APP_URL` |
| Callback URL (user authorization) | `PUBLIC_APP_URL/api/v1/github/callback` | same |
| "Request user authorization (OAuth) during installation" | **Enabled** | **Enabled** |
| Setup URL | (not used; callback handles setup) | (same) |
| Redirect on update | Enabled | Enabled |
| Webhook URL | `PUBLIC_APP_URL/api/v1/webhooks/github` | `PUBLIC_APP_URL/api/v1/webhooks/github-code` |
| Webhook secret | `GITHUB_WEBHOOK_SECRET` (≥ 32 random bytes) | `GITHUB_CODE_WEBHOOK_SECRET` |
| Where can it be installed | Any account | Any account |
| Expire user authorization tokens | Enabled | Enabled |

Stored as environment variables: `GITHUB_APP_ID`, `GITHUB_APP_SLUG`, `GITHUB_APP_CLIENT_ID`, `GITHUB_APP_CLIENT_SECRET`, `GITHUB_APP_PRIVATE_KEY_PATH`, `GITHUB_WEBHOOK_SECRET` and the `GITHUB_CODE_*` equivalents (see [14-DEPLOYMENT](14-DEPLOYMENT.md) §4). Private keys are mounted as read-only files, never committed.

For local development, use a separate pair of dev apps and a tunnel (e.g. `smee.io` or `cloudflared`) to forward webhooks to `localhost` — instructions in [14-DEPLOYMENT](14-DEPLOYMENT.md) §2.4.

## 3. Permissions and events

### 3.1 Core App (read-only)
| Permission | Access | Why |
|---|---|---|
| Metadata | Read | Mandatory; repository list |
| Deployments | Read | `deployment`, `deployment_status` events and API |
| Actions | Read | `workflow_run` events (deployments via workflows) |
| Checks | Read | Show CI status next to deployments |
| Commit statuses | Read | Same as above for status-based CI |

Subscribed events: `installation`, `installation_repositories`, `deployment`, `deployment_status`, `workflow_run`, `repository` (rename/archive/transfer), `github_app_authorization`.

### 3.2 Code Access App
| Permission | Access | Why |
|---|---|---|
| Metadata | Read | Mandatory |
| Contents | Read & write | Read files/compare diffs; create a new branch and commit for an approved suggestion. **Write is used only by `suggestions.create_pull_request`.** |
| Pull requests | Read & write | Open a draft PR; read PR state (merged/closed) |
| Checks | Read | Fix verification (check runs on the PR head) |
| Commit statuses | Read | Fix verification for status-based CI |
| Workflows | **Not requested** | StackWatch must never modify `.github/workflows/*` (GitHub also blocks it without this permission — defense in depth) |

Subscribed events: `installation`, `installation_repositories`, `push`, `pull_request`, `check_suite`, `check_run`, `status`.

> Why `push` only here: GitHub delivers `push` events only to apps with Contents permission. Projects choosing `push_to_branch` as deployment source therefore require the Code Access App (installation only; no code access grant is needed to record deployments from push metadata). This is shown in the project settings UI.

## 4. Installation and linking flow (with OAuth verification)

The `installation_id` returned to a callback URL can be forged by a malicious user. StackWatch therefore links an installation only after verifying with a **GitHub user-to-server token** that the current user can access it.

```mermaid
sequenceDiagram
    autonumber
    actor U as User (owner/admin)
    participant W as StackWatch web
    participant A as StackWatch API
    participant G as GitHub
    U->>W: Click "Install StackWatch Core"
    W->>A: GET /github/install-url?organization_id=..&app=core
    A->>A: create state = signed(org_id, user_id, app_kind, nonce, exp=10 min)<br/>store nonce in Redis
    A-->>W: https://github.com/apps/<slug>/installations/new?state=...
    U->>G: Install on selected repositories, authorize
    G->>A: redirect GET /github/callback?code&installation_id&setup_action&state
    A->>A: verify state signature, expiry, nonce (single use), session user == state user, role ≥ admin
    A->>G: POST /login/oauth/access_token (code, client_id, client_secret)
    G-->>A: user access token (kept in memory only)
    A->>G: GET /user/installations (user token)
    A->>A: installation_id must be in the list, else 403 installation_not_accessible
    A->>G: GET /app/installations/{id} (app JWT)
    A->>A: upsert github_installations (fail with installation_already_linked if linked to another org)
    A->>A: audit github.installation_linked; enqueue github.sync_installation
    A-->>U: 302 /o/<slug>/integrations?github=connected
```

Rules:
- The user token is used only for the verification calls and discarded; it is never stored or logged.
- `setup_action=update` re-syncs repositories; `setup_action=request` (installation requested by a non-admin of the GitHub org) shows "Waiting for GitHub organization owner approval".
- If the installation is already linked to the same organization, the callback just re-syncs.

## 5. Webhooks

### 5.1 Processing pipeline
1. Read the **raw request body** (do not parse JSON first). Reject bodies > 25 MB (`413`).
2. Verify `X-Hub-Signature-256` = `sha256=` + HMAC-SHA256(secret, raw_body) using `hmac.compare_digest`. The secret is chosen by endpoint (`/github` → Core secret, `/github-code` → Code secret). Failure → `401 invalid_signature`, log warning with delivery ID and source IP, **no** DB write.
3. Insert into `github_webhook_deliveries` with unique `delivery_id` (`X-GitHub-Delivery`). On unique violation → return `202` (duplicate, already accepted).
4. Return `202 Accepted` immediately (GitHub expects a response within 10 s).
5. Enqueue `github.process_webhook(delivery_id)`; the task dispatches by `event`/`action`, marks the delivery `processed`, `ignored` (irrelevant event or unknown installation) or `failed` (after retries).
6. Events for installations not linked to any organization are stored as `ignored` (they may be linked moments later; installation events re-sync anyway).

### 5.2 Event handling

| Event (action) | App | Handling |
|---|---|---|
| `installation` (`created`) | both | If not yet linked (callback not completed), store as ignored; linking happens in the callback |
| `installation` (`deleted`) | both | Set `removed_at`; repositories lose coverage; active code access grants for affected projects are revoked by `system` with audit entry; deployment ingestion from GitHub stops |
| `installation` (`suspend` / `unsuspend`) | both | Set/clear `suspended_at` |
| `installation` (`new_permissions_accepted`) | both | Refresh `permissions` |
| `installation_repositories` (`added`/`removed`) | both | Upsert repositories / clear coverage column; if a connected project's repository lost Core coverage, show warning on project |
| `repository` (`renamed`, `archived`, `transferred`) | core | Update `full_name`, `is_archived`; transferred out of the installation → coverage removed |
| `deployment` (`created`) | core | For each project whose `repository_id` matches, `deployment_source=github_deployments` and `environment` equals `payload.deployment.environment`: upsert deployment (`status=pending`, `external_id = deployment.id`, sha, ref, creator login as author) |
| `deployment_status` (`created`) | core | Update status (`in_progress`, `success`, `failure`, `error`, `inactive`); on first terminal state set `finished_at`; on `success` → schedule comparisons; on `failure`/`error` → open `deployment_failed` incident (severity `minor`) |
| `workflow_run` (`completed`) | core | For projects with `deployment_source=workflow_runs` and matching `deployment_workflow_name` (`payload.workflow_run.name`) and branch: upsert deployment with `external_id = run.id`, `commit_message = head_commit.message`, `commit_author = head_commit.author.name`, status from `conclusion` (`success`→`success`; `failure`/`timed_out`→`failure`; `cancelled`/`skipped` → ignored) |
| `push` | code_access | For projects with `deployment_source=push_to_branch` and `ref == refs/heads/<deployment_branch>`: upsert deployment (`external_id = after`, status `success`, `finished_at = head_commit.timestamp` or received time); this is an *inferred* deployment and labelled so in the UI |
| `pull_request` (`closed`, `reopened`, `synchronize`) | code_access | Only for PRs in `pull_request_proposals` (match by repo + number): update status (`merged` if `merged=true`, else `closed`), `merge_commit_sha`, `head_sha`; trigger `suggestions.verify_fix` |
| `check_suite` / `check_run` (`completed`) / `status` | code_access | Match proposals by `head_sha`; aggregate check status (`pending` until all complete; `failure` if any failed; `success` if all succeeded/neutral/skipped) |
| `github_app_authorization` (`revoked`) | core | Nothing stored per user; log for audit |
| anything else | — | `ignored` |

Note: webhook deliveries are processed asynchronously; ordering is not guaranteed. Handlers must be order-independent (e.g. a `deployment_status` arriving before `deployment` creates the deployment from the status payload, which embeds the deployment object).

## 6. Calling the GitHub API

- **App JWT:** RS256, `iat = now - 60 s`, `exp = now + 9 min`, `iss = app client ID` (or app ID). Generated per call batch.
- **Installation access token:** `POST /app/installations/{id}/access_tokens` with **narrowed scope** — always pass `repositories: [<repo name>]` and the minimum `permissions` for the operation (e.g. `{"contents":"read"}` for analysis, `{"contents":"write","pull_requests":"write"}` only inside `create_pull_request`). Tokens live 1 h; StackWatch caches read-scoped tokens in Redis (encrypted with `ENCRYPTION_KEYS`, TTL 50 min, key includes repo and permission set). Write-scoped tokens are **never cached**.
- **Client:** `GitHubClient` wraps `httpx` with base URL `GITHUB_API_BASE_URL`, headers `Accept: application/vnd.github+json`, `X-GitHub-Api-Version: 2022-11-28`, timeouts (connect 5 s, read 20 s), retries on `502/503/504` and secondary rate limits (respect `Retry-After`), and redacts tokens from logs.
- Tokens are never returned by any StackWatch API, never sent to the LLM, never written to the DB in plaintext.

### 6.1 Read operations used for AI evidence (Code Access App + grant)
| Operation | Endpoint | Limits |
|---|---|---|
| Compare deployment with previous deployment | `GET /repos/{o}/{r}/compare/{base}...{head}` | Use file list + patches; max 300 changed files considered; patches truncated per [11-AI-ENGINE](11-AI-ENGINE.md) §3 |
| Fetch file at commit | `GET /repos/{o}/{r}/contents/{path}?ref={sha}` | Max 20 files, 100 KB each, 300 KB total; deny-listed paths skipped |
| Commit metadata | `GET /repos/{o}/{r}/commits/{sha}` | Message and author only |

## 7. Pull Request approval workflow

### 7.1 Preconditions (checked by the API before enqueuing, and again inside the task)
1. Suggestion `status = ready`.
2. User role ≥ `admin` in the suggestion's organization.
3. Project has an active code access grant with scope `read_write` for the suggestion's repository.
4. Repository is covered by an active, non-suspended Code Access App installation.
5. Request `diff_sha256` equals the stored `code_suggestions.diff_sha256` (protects against approving something other than what was displayed).
6. `confirm_repository_full_name` equals the repository's `full_name` (case-insensitive).
7. No existing `pull_request_proposals` row for the suggestion (otherwise return it — idempotent).

The API then inserts `pull_request_proposals` (`status=creating`, approver, time, approved diff hash), writes audit `pull_request.approved`, adds an incident event, and enqueues `suggestions.create_pull_request(proposal_id)`.

### 7.2 Creation steps (`suggestions.create_pull_request`, Redis lock per proposal)
1. Mint a write-scoped installation token for this single repository.
2. Read default branch head SHA. For every changed file, read its blob SHA at head and compare with the content SHA at `base_sha`. If any differs → `status=failed`, `error_code=base_changed`, suggestion `status=stale` (user can regenerate).
3. Create branch ref `refs/heads/stackwatch/suggestion-<8>` from head. If it already exists and points to a StackWatch commit for this proposal, continue; otherwise fail with `branch_exists`.
4. Create blobs → tree (base tree = head tree) → commit (message: `fix: <short title> (StackWatch suggestion <8>)`, author = app bot) → update **only the new branch ref**.
5. Open a **draft** PR: base = default branch, head = new branch. Body (template below). Never request reviewers automatically, never enable auto-merge, never merge.
6. Store PR number, URL, head SHA, `status=open`; suggestion `status=pr_created`; audit `pull_request.created` with diff hash; incident event; notification `pull_request.created`.

Every step is idempotent: on retry, existing branch/commit/PR are detected and reused.

### 7.3 PR body template
```
## StackWatch suggested change (draft)

**Incident:** <title> — <link to StackWatch incident>
**Approved by:** <full name> on <UTC timestamp>
**Confidence:** <low|medium|high> · **Risk:** <low|medium|high>

### Why
<rationale — plain text, generated from the analysis>

### Evidence
- <evidence summary lines with StackWatch links>

### Suggested tests
- <test suggestions>

> ⚠️ This change was proposed by an AI system based on the evidence above and has not been executed by StackWatch.
> Review it like any other contribution. StackWatch will never merge or deploy it.
```

### 7.4 Fix verification
```mermaid
stateDiagram-v2
    [*] --> not_started
    not_started --> pending: PR opened
    pending --> pending: checks running / PR merged, waiting for deployment
    pending --> inconclusive: PR closed unmerged / no deployment within 7 days / insufficient data
    pending --> verified: deployment containing merge commit succeeded AND 60-min window healthy
    pending --> not_verified: 60-min window unhealthy
```
- `checks_status` is updated from check events (informational; it does not decide verification).
- A deployment "contains" the merge commit if its `commit_sha` equals `merge_commit_sha`, or the compare API (`merge_commit_sha...deployment_sha`) reports `ahead`/`identical`.
- When such a deployment succeeds, the proposal stores `verification_deployment_id` and `verification_window_ends_at = finished_at + 60 min`; `suggestions.dispatch_due_verifications` (every 5 min) evaluates proposals whose window has ended, and marks proposals `inconclusive` when merged more than 7 days ago without a matching deployment.
- Healthy window rules are in [10-MONITORING-ENGINE](10-MONITORING-ENGINE.md) §10.

## 8. Revocation and cleanup

| Action | Effect |
|---|---|
| User revokes code access grant in StackWatch | Immediately blocks reads and PR creation; cached read tokens for the repo are deleted from Redis; file excerpts in analyses purged within 24 h; audit `code_access.revoked` |
| Code Access App uninstalled on GitHub | Same as above for all affected projects (actor `github`) |
| Core App uninstalled | Repository coverage removed; projects show "Repository disconnected"; historical deployments kept |
| Organization deleted in StackWatch | Installations unlinked (GitHub side remains; the UI tells the user to uninstall on GitHub) |

## 9. Testing GitHub integration

- Unit: signature verification (valid, invalid, missing header, wrong secret per endpoint), state token tampering/expiry/reuse, event mapping functions using recorded payload fixtures in `tests/fixtures/github/*.json`.
- Integration: `respx` mocks for GitHub REST; full PR creation path including `base_changed`, `branch_exists` and retry idempotency.
- E2E: Playwright uses `GITHUB_API_BASE_URL` pointing to the `github-stub` service (a tiny FastAPI app in `apps/api/tests/stubs/github_stub.py`) and posts signed webhook fixtures.
- Manual pre-release: install both dev apps on a sandbox repository and run the checklist in [13-TESTING](13-TESTING.md) §8.
