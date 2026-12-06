# 12 — Security

> **Related:** [06-BACKEND-GUIDE](06-BACKEND-GUIDE.md) §6 · [09-GITHUB-INTEGRATION](09-GITHUB-INTEGRATION.md) · [10-MONITORING-ENGINE](10-MONITORING-ENGINE.md) §3 · [11-AI-ENGINE](11-AI-ENGINE.md) §3 · [13-TESTING](13-TESTING.md) §5

## 1. Threat model (summary)

| Asset | Threats | Primary controls |
|---|---|---|
| User accounts | Credential stuffing, session theft, CSRF | Argon2id, rate limits, HTTP-only cookies, SameSite, CSRF tokens, session revocation |
| Organization data | Cross-tenant access (IDOR) | Membership-joined queries, 404 for foreign resources, isolation tests |
| GitHub access | Token leakage, installation hijacking, unwanted writes | Two apps, narrowed short-lived tokens, OAuth-verified linking, approval + diff hash, no write-token caching |
| Internal network | SSRF via monitor URLs, redirects, DNS rebinding, Discord URLs | netguard (validate, resolve, pin IP), redirect re-validation, network egress rules, Discord URL allow-list |
| Secrets (keys, monitor headers, webhook URLs) | Disclosure via logs, API, AI prompts | Encryption at rest, masking, redaction, never returned |
| AI pipeline | Prompt injection, data exfiltration to provider, hallucinated certainty | No tools, delimited untrusted data, validation, redaction, opt-in source access |
| Webhooks/ingest | Forged events, replay, flooding | HMAC verification, delivery-ID dedup, rate limits, size limits, deploy tokens |
| Platform | Abuse (using StackWatch to attack or spam third parties) | Interval minimum 60 s, monitor limits, per-org rate limits, identifiable User-Agent, abuse contact, opt-in confirmation for non-member email recipients |

## 2. Authentication

- **Passwords:** Argon2id (`argon2-cffi` defaults: time_cost=3, memory_cost=64 MiB, parallelism=4; re-hash on login when parameters change). Length 10–128; rejected if in the bundled top-100k common passwords list or equal to the email.
- **Sessions:** opaque 256-bit random tokens; only SHA-256 hashes stored. Cookie `sw_session`: `HttpOnly; Secure; SameSite=Lax; Path=/`. Idle timeout 7 days, absolute 30 days. Rotated on login and password change; all sessions revoked on password reset.
- **Email tokens:** 256-bit random, hashed, single use; verification valid 48 h, reset valid 30 min, invitation valid 7 days.
- **Account enumeration:** login and password reset return generic responses. Signup returns `409 email_taken` for an existing email — an accepted, documented risk mitigated by signup rate limits (common SaaS trade-off for usability).
- **Brute force:** per-IP and per-email limits (§7). After 10 failed logins for an email within 1 hour, further attempts for that email require waiting 15 minutes (returns `429`), and the account owner receives an email notice.
- **2FA:** Optional RFC 6238 TOTP two-factor authentication with Fernet-encrypted secrets, Redis 30s time-step replay prevention, 8 SHA-256 hashed single-use recovery codes, and 5-minute single-use login challenge tokens. GitHub write actions additionally require typed confirmation.

## 3. Authorization and data isolation

- Every request resolves the user → memberships. Resource loaders query with a join on `memberships` for the current user, e.g.:
  ```sql
  SELECT m.* FROM monitors m
  JOIN memberships ms ON ms.organization_id = m.organization_id AND ms.user_id = :user_id
  WHERE m.id = :monitor_id AND m.deleted_at IS NULL
  ```
  No row → `404`. Role below required → `403`.
- Collection endpoints always filter by the `org_id` path parameter **after** verifying membership of that org.
- Background tasks receive IDs and re-load data; any data they write inherits `organization_id` from the parent record, never from task arguments alone.
- Cross-tenant references are validated: e.g. connecting a repository requires `repository.organization_id == project.organization_id`; notification channel `project_ids` must belong to the same org.
- Automated **isolation test suite** (see [13-TESTING](13-TESTING.md) §5.1) calls every endpoint with a user from another organization and expects `404`.
- **PostgreSQL Row-Level Security (Phase 11.2):** defense-in-depth policies enabled across `organizations`, `memberships`, `audit_logs`, `incident_events`, `ai_feedback`, and all `organization_id` tenant tables for the non-`BYPASSRLS` role `stackwatch_app`, scoped via transaction-local GUCs (`app.current_org_id`, `app.current_user_id`, `app.rls_bypass`) set by the session dependency layer (`set_rls_context` in [db.py](../../Backend/app/core/db.py)) and enforced via `public.app_has_org_access(uuid)`. `stackwatch_app` holds `SELECT, INSERT` only (no `UPDATE`/`DELETE`) on `audit_logs`.

## 4. Secrets management

| Secret | Where it lives | Notes |
|---|---|---|
| `SECRET_KEY` | Environment | Signs OAuth `state` and other short-lived signed values (HMAC-SHA256) |
| `ENCRYPTION_KEYS` | Environment | Comma-separated Fernet keys; first encrypts, all decrypt (MultiFernet). Rotation: prepend new key, deploy, run `python -m app.scripts.reencrypt`, then remove old key |
| GitHub App private keys | Read-only mounted files (`/run/secrets/...`) | Never in env vars or images |
| GitHub client secrets, webhook secrets | Environment | |
| `LLM_API_KEY`, SMTP credentials | Environment | |
| Database/Redis passwords | Environment | |
| Monitor headers/bodies, Discord webhook URLs, email recipient lists | DB, Fernet-encrypted (`*_encrypted`) | Decrypted only in the worker or service that uses them; API returns masked previews |
| Deploy tokens | DB as SHA-256 hash + prefix | Shown once at creation |
| GitHub installation tokens | Not stored in DB; read-scoped tokens cached encrypted in Redis ≤ 50 min | Write-scoped never cached |
| GitHub user OAuth tokens | Memory only during callback | Never stored |

Rules: `.env` files are git-ignored; `.env.example` contains placeholders only; CI runs `gitleaks` on every PR; production secrets are stored in the deployment host's secret store / CI environment secrets, never in the repository; secrets are typed `SecretStr` in settings.

## 5. SSRF prevention (monitors, SSL checks, test checks)

Implemented once in `app/core/netguard.py` and used by every outbound request to a user-supplied URL.

1. **URL validation:** scheme `http` or `https` only; no userinfo (`user:pass@`); host required; IDN hosts converted to punycode; max length 2048; **ports allowed:** 80, 443, and 1024–65535 (except 2375, 2376, 2379, 2380, 3306, 5432, 5984, 6379, 6443, 9200, 9300, 10250, 11211, 27017 — common internal service ports). Hostnames `localhost`, `*.localhost`, `*.local`, `*.internal`, `*.home.arpa`, and bare single-label names are rejected.
2. **Literal IPs and resolution:** literal IPs (including decimal/octal/hex forms, which are normalized by `ipaddress`) and every A/AAAA record must not fall into blocked ranges:
   - IPv4: `0.0.0.0/8`, `10.0.0.0/8`, `100.64.0.0/10`, `127.0.0.0/8`, `169.254.0.0/16`, `172.16.0.0/12`, `192.0.0.0/24`, `192.0.2.0/24`, `192.88.99.0/24`, `192.168.0.0/16`, `198.18.0.0/15`, `198.51.100.0/24`, `203.0.113.0/24`, `224.0.0.0/4`, `240.0.0.0/4`, `255.255.255.255/32`
   - IPv6: `::/128`, `::1/128`, `::ffff:0:0/96` (checked by mapped IPv4), `64:ff9b::/96` (checked by embedded IPv4), `100::/64`, `2001::/32`, `2001:db8::/32`, `fc00::/7`, `fe80::/10`, `ff00::/8`
   - Implementation: `ip.is_global` plus the explicit list above.
3. **IP pinning:** the request connects to the validated IP (custom httpx transport) with the original Host header and SNI — prevents DNS rebinding (TOCTOU).
4. **Redirects:** never followed automatically; each `Location` is re-validated from step 1; max 5 hops.
5. **Limits:** total timeout ≤ 30 s, body read ≤ 1 MB, no cookies persisted, no proxy environment variables honored (`trust_env=False`).
6. **Response exposure:** only status, timings and a 2 KB redacted snippet on failure are stored/shown — limits usefulness of any bypass for data exfiltration.
7. **Network layer (defense in depth):** `worker-checks` and `api` containers run on a Docker network whose egress is filtered by host firewall rules (`DOCKER-USER` iptables chain) to drop traffic to RFC1918, link-local (cloud metadata `169.254.169.254`) and the host's own addresses, except the explicitly allowed Postgres/Redis addresses. See [14-DEPLOYMENT](14-DEPLOYMENT.md) §6.4.
8. **Development override:** `CHECK_ALLOW_PRIVATE_TARGETS=true` permits private targets (for the local `mock-target` service). The app refuses to start with this flag in `production`.
9. **Other outbound URLs:** Discord webhook URLs must match `^https://(discord\.com|discordapp\.com)/api/webhooks/\d+/[\w-]+$`; GitHub and LLM base URLs come from operator configuration only, never from users.

## 6. Webhook and ingest verification

- GitHub: HMAC-SHA256 over the raw body with the endpoint's secret, constant-time comparison, reject missing/invalid signatures with `401` and no persistence; deduplicate by `X-GitHub-Delivery`; max body 25 MB; processing is asynchronous and idempotent. Secrets rotated by updating the app setting and the env var (support for two secrets during rotation: `GITHUB_WEBHOOK_SECRET_PREVIOUS`).
- Deploy tokens: prefix lookup + constant-time hash comparison; scoped to one project; revocable; `last_used_at` updated; rate limited; `Idempotency-Key` honored for 24 h.
- OAuth `state`: HMAC-signed, includes org, user, app kind, nonce, expiry (10 min); nonce single-use in Redis.

## 7. Rate limiting

Implemented in Redis (sliding window, `core/ratelimit.py`); keys include the dimension (`ip`, `user`, `org`, `email`, `token`). When Redis is unavailable, auth endpoints **fail closed** (`503`), other endpoints fail open with an error log.

| Endpoint group | Limit |
|---|---|
| `POST /auth/login` | 5/min per IP; 10/hour per email |
| `POST /auth/signup` | 3/hour per IP |
| `POST /auth/forgot-password`, `/auth/resend-verification` | 3/hour per email; 10/hour per IP |
| `POST /auth/reset-password`, `/auth/verify-email`, `/notification-recipients/confirm` | 10/hour per IP |
| Authenticated API (general) | 300/min per user; 1,000/min per org |
| `POST /projects/{id}/monitors/test` | 10/min per user; 30/min per org |
| `POST /incidents/{id}/analyses`, code suggestions | 10/hour per user (plus daily org limits) |
| `POST /code-suggestions/{id}/pull-request` | 5/hour per user |
| `POST /notification-channels/{id}/test` | 5/min per channel |
| `POST /ingest/deployments` | 60/min per token |
| `POST /webhooks/*` | 600/min per source IP (GitHub publishes its IP ranges; optional allow-list in Caddy) |

## 8. Transport and browser security

- HTTPS only (Caddy, automatic certificates); HSTS `max-age=31536000; includeSubDomains`.
- Headers: `Content-Security-Policy: default-src 'self'; script-src 'self' 'nonce-<n>'; style-src 'self' 'unsafe-inline'; img-src 'self' data: https://avatars.githubusercontent.com; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self' https://github.com`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy: camera=(), microphone=(), geolocation=()`.
- No CORS (same-origin); the API rejects cross-origin unsafe requests via `Origin` checks.
- Never render untrusted HTML; React escaping plus a safe Markdown subset renderer for AI text.
- CSV exports neutralize formula injection.

## 9. Audit logging

Written in the same DB transaction as the action (`audit.record()`); entries are append-only (the production DB role has only `INSERT, SELECT` on `audit_logs`; retention deletion runs with a separate maintenance role).

| Category | Actions |
|---|---|
| Auth | `auth.signup`, `auth.login_succeeded`, `auth.login_failed` (email hash only), `auth.logout`, `auth.password_changed`, `auth.password_reset`, `auth.session_revoked`, `auth.totp_enabled`, `auth.totp_disabled`, `auth.totp_recovery_used`, `auth.totp_recovery_regenerated`, `user.deleted` |
| Organization | `organization.created`, `organization.updated`, `organization.deleted`, `member.invited`, `member.joined`, `member.role_changed`, `member.removed`, `ownership.transferred` |
| Projects/monitors | `project.created`, `project.deleted`, `monitor.created`, `monitor.updated` (changed fields, no secret values), `monitor.deleted`, `deploy_token.created`, `deploy_token.revoked` |
| GitHub | `github.installation_linked`, `github.installation_link_rejected`, `github.installation_removed`, `repository.connected`, `repository.disconnected`, `code_access.granted`, `code_access.revoked` |
| AI & code | `analysis.requested`, `code_suggestion.requested`, `code_suggestion.rejected`, `pull_request.approved`, `pull_request.created`, `pull_request.failed` |
| Notifications | `notification_channel.created`, `notification_channel.updated`, `notification_channel.deleted` |
| Security events | `security.webhook_signature_invalid` (system, no org), `security.blocked_target` |

Audit metadata never contains secrets, tokens, header values or code.

## 10. AI-specific security

- Model has no tools/functions with side effects; all outputs are validated and human-reviewed.
- Evidence redaction (see [11-AI-ENGINE](11-AI-ENGINE.md) §3.1) and size limits; monitor headers/bodies never included.
- Source code sent only with an active grant, only relevant excerpts; the grant screen discloses that excerpts are sent to the configured LLM provider and its data-retention terms (operator must configure a provider with no-training/zero-retention terms in production).
- Code suggestions cannot touch workflows, lockfiles or sensitive paths; PRs are drafts on new branches; approval bound to diff hash.

## 11. Dependency and supply-chain security

- Lockfiles committed; `pip-audit` / `pnpm audit` in CI (fail on high/critical with a fix available); Dependabot weekly.
- Docker images: pinned base image digests (`python:3.12-slim`, `node:22-alpine`), non-root user, read-only root filesystem where possible, no build tools in runtime stage; Trivy image scan in CI.
- GitHub Actions in our repo: pinned to commit SHAs, `permissions:` minimal per job, no `pull_request_target` with checkout of untrusted code.

## 12. Security operations

- Backups encrypted at rest (managed DB); restore drill quarterly.
- Incident response: revoke keys (GitHub app keys can be regenerated, Fernet rotation procedure above), invalidate sessions (`UPDATE user_sessions SET revoked_at = now()`), notify affected users within 72 h where required.
- `security.txt` served by the web app with a contact address; responsible disclosure policy in the public docs.

## 13. Security checklist per pull request

- [ ] New endpoints use resource loaders/role dependencies; isolation test added.
- [ ] No secrets or tokens in logs, responses, audit metadata or AI evidence.
- [ ] Outbound requests to user-controlled URLs go through `netguard`/`safe_target_client()`.
- [ ] Input validated by Pydantic with explicit max lengths.
- [ ] Rate limit considered for new unauthenticated or expensive endpoints.
- [ ] Audit entry added for security-relevant actions.
- [ ] GitHub write paths require approval, role and grant checks.
