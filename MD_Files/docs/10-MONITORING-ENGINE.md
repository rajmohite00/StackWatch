# 10 — Monitoring Engine

> **Modules:** `app/modules/monitors`, `app/modules/checks`, `app/modules/comparisons`, `app/core/netguard.py`
> **Related:** [02-PRD](02-PRD.md) F-06–F-10, F-13, F-14, F-21 · [07-DATABASE-SCHEMA](07-DATABASE-SCHEMA.md) §3.3 · [12-SECURITY](12-SECURITY.md) §5

## 1. Overview

```mermaid
flowchart LR
    beat[Celery beat<br/>every 15 s] --> disp[checks.dispatch_due]
    disp -->|FOR UPDATE SKIP LOCKED| mon[(monitors)]
    disp --> q[[queue: checks]]
    q --> run[checks.run_check]
    run --> guard[netguard<br/>validate + resolve + pin IP]
    guard --> http[httpx request<br/>timeouts, size cap]
    http --> eval[evaluate status,<br/>assertions, latency]
    eval --> store[(check_results)]
    eval --> sm[state machine<br/>monitors.current_state]
    sm --> inc[incidents]
    sm -->|failure below threshold| recheck[re-check in 20 s]
    roll[checks.rollup_hour] --> rollups[(check_rollups_hourly)]
    cmp[comparisons.evaluate_deployment] --> store
```

## 2. Scheduling

- Each monitor stores `next_check_at`. On creation it is `now() + random(0..min(interval, 60) s)` (jitter to spread load).
- `checks.dispatch_due` (every 15 s via beat):
  ```sql
  SELECT id, next_check_at FROM monitors
  WHERE status = 'active' AND deleted_at IS NULL AND next_check_at <= now()
  ORDER BY next_check_at
  LIMIT 500
  FOR UPDATE SKIP LOCKED;
  ```
  For each row: enqueue `checks.run_check(monitor_id, scheduled_at=next_check_at, attempt=1)` and set `next_check_at = next_check_at + interval` (if that is still in the past — e.g. after downtime of StackWatch — set `now() + interval` to avoid bursts). Commit. Repeat while 500 rows were returned (max 10 loops per tick).
- Missed schedule detection: if `now() - scheduled_at > interval` when the task starts, the check still runs but is logged as `checks.late` (metric for capacity alerts).
- Paused monitors are skipped; resuming sets `next_check_at = now()`.
- Beat schedule (all UTC): `checks.dispatch_due` every 15 s · SSL sweep (`checks.dispatch_ssl_due`) hourly · `comparisons.dispatch_due` every minute · `suggestions.dispatch_due_verifications` every 5 min · `checks.rollup_hour` at minute 5 · `maintenance.manage_partitions` daily 01:00 · `maintenance.retention_cleanup` daily 02:00.

## 3. Executing an HTTP/API check

`checks.service.run_check()` steps:

1. Load monitor (skip if deleted/paused). Decrypt headers/body in memory.
2. **Validate URL** with `netguard.validate_url()` (scheme `http`/`https`, no credentials in URL, host present, port allowed, length ≤ 2048).
3. **Resolve DNS** with `netguard.resolve_and_check(host)`: resolve A and AAAA (timeout 3 s); **every** resolved address must be public (blocked ranges in [12-SECURITY](12-SECURITY.md) §5). Pick the first allowed address.
4. **Send the request** using `safe_target_client()`:
   - Connects to the pinned IP while sending the original `Host` header and TLS SNI (custom httpx transport), so DNS rebinding between validation and connection is impossible.
   - Timeouts: connect 5 s, read = remaining budget, total = `timeout_ms` (hard deadline enforced with a monotonic clock).
   - TLS verification on (certifi). Certificate errors produce `tls_error` (the SSL check reports details separately).
   - Headers: monitor headers + `User-Agent: StackWatch-Monitor/1.0 (+https://<public host>/bot)`; `Accept-Encoding: gzip`.
   - Redirects: handled manually when `follow_redirects` is true — max 5 hops; **each hop is re-validated** (steps 2–3). Otherwise 3xx responses are evaluated as-is.
   - Body: streamed; read at most **1 MB** (decompressed). Beyond that the check fails with `response_too_large` only if assertions require the body; otherwise reading stops and the check is evaluated on headers/status.
5. Measure timings (DNS, connect, TLS, TTFB, total) with `time.perf_counter()` via httpx trace extensions.
6. **Evaluate**: status code in `expected_status_codes` → assertions (§5) → latency threshold (§6).
7. On failure, store a response snippet: first 2 KB of the body, decoded as UTF-8 with replacement, passed through `redaction.redact_text()`; non-text content types store `[binary content, N bytes]`.
8. Write `check_results`, update monitor counters and state (§6) in one transaction; enqueue follow-ups after commit.

Concurrency: the `worker-checks` container runs `celery worker -Q checks --pool threads --concurrency 64`. Because each check has a hard deadline (≤ 30 s), one slow target cannot block others beyond its own thread.

## 4. Status code expression

`expected_status_codes` is a comma-separated list of codes or inclusive ranges: `200-299`, `200,204,301-302`. Parsed and validated at save time (codes 100–599, max 20 parts). Defaults: `http` → `200-399`, `api` → `200-299`.

## 5. Assertions (API monitors)

Stored as JSON list (max 10):

| Type | Fields | Passes when |
|---|---|---|
| `body_contains` | `value` (≤ 200 chars) | Body (first 1 MB) contains `value` |
| `body_not_contains` | `value` | Body does not contain `value` |
| `json_path_exists` | `path` | Path resolves |
| `json_path_equals` | `path`, `value` (string/number/bool/null) | Path resolves and equals value (type-strict) |
| `header_equals` | `name`, `value` | Response header (case-insensitive name) equals value |
| `response_time_below` | `value` (ms) | Total response time < value |

Path syntax is a deliberately small subset implemented in `checks/jsonpath.py`: `$` root, `.key`, `["key with spaces"]`, `[index]`. No filters or wildcards (keeps evaluation safe and predictable). Invalid JSON with a JSON assertion → assertion fails with reason `invalid_json`.

## 6. Monitor state machine and incidents

States: `unknown` → `up` / `degraded` / `down`.

- A check is **successful** if there is no error and status/assertions pass. A successful check whose response time exceeds `latency_threshold_ms` is **degraded** (counts as *up* for uptime).
- On failure: `consecutive_failures += 1`, `consecutive_successes = 0`.
  - If `consecutive_failures < failure_threshold`: state unchanged; enqueue a **confirmation re-check** with `countdown=20 s` (`attempt = previous + 1`), unless the next scheduled check is sooner than 30 s.
  - If `consecutive_failures == failure_threshold`: state → `down`; open (or update) incident `monitor_down` with `dedup_key = monitor_down:<monitor_id>`, severity `critical`, title `"<monitor name> is down"`; correlate suspected deployment; enqueue notifications (`incident.opened`) and AI analysis (if enabled).
  - If already `down`: append `check_failed` incident events, but at most one event per 5 minutes (later failures are summarized as `check_failures_summarized` with a count).
- On success: `consecutive_successes += 1`, `consecutive_failures = 0`.
  - If state is `down` and `consecutive_successes >= recovery_threshold`: state → `up`/`degraded`; resolve the incident (`resolution=auto`); notify `incident.resolved`.
  - Otherwise state → `up` or `degraded`.
- A `degraded` state does not open incidents in v1.0 (it is shown in the UI and used by regression detection).
- Checks with `error_kind = internal_error` (a StackWatch fault, e.g. worker crash) are **not** counted as target failures and do not change counters.

## 7. Error kinds

| `error_kind` | Meaning |
|---|---|
| `timeout` | Total deadline exceeded |
| `dns_failure` | Name could not be resolved |
| `connection_refused` | TCP connection refused |
| `connection_error` | Reset, unreachable, other network errors |
| `tls_error` | TLS handshake or certificate validation failed |
| `http_status` | Status code not in expected set |
| `assertion_failed` | One or more assertions failed |
| `blocked_target` | Resolved to a blocked address (SSRF guard) — also notifies the org admins once per day per monitor |
| `too_many_redirects` | More than 5 redirects |
| `response_too_large` | Body over 1 MB when needed for assertions |
| `internal_error` | StackWatch-side failure (excluded from uptime) |

## 8. Latency measurement and uptime calculation

- **Response time** = total time from start of DNS resolution to the last byte read (or to headers for `HEAD`), in ms.
- **Percentiles:** computed in SQL with `percentile_cont(0.5|0.95|0.99) WITHIN GROUP (ORDER BY response_time_ms)` over successful checks only (failed checks are counted in error rate, not latency).
- **Uptime %** for a period = `successful_checks / counted_checks × 100`, where `counted_checks` excludes `internal_error` checks and confirmation re-checks (`attempt > 1`) are **included** (they are real observations). Displayed with 2 decimals (e.g. 99.95%). When `counted_checks = 0`, uptime is `null` ("No data").
  - This is a check-based (sample) uptime, appropriate because intervals are fixed per monitor. Project uptime = mean of monitor uptimes weighted by check count.
- **Daily uptime bars** (90 days) come from `check_rollups_hourly` summed by day in the user's timezone offset provided by the client (`?tz=Europe/Berlin`).
- **Rollups:** `checks.rollup_hour` aggregates the previous full hour (and re-aggregates the hour before that to catch late writes) with `INSERT ... ON CONFLICT (monitor_id, bucket_start) DO UPDATE`.
- **Metrics endpoint bucketing:** `24h` → raw checks bucketed per 5 min; `7d` → hourly rollups; `30d` and `90d` → rollups bucketed per 6 h / 1 day. (Percentiles over multiple hourly buckets are approximated by the max of hourly p95s for `p95` and a count-weighted mean for `avg`; documented in the chart tooltip as "approx." for ranges ≥ 30 d.)

## 9. Baselines and regression detection

### 9.1 Windows
For a deployment with finish time **T** (status `success`):

| Phase | Before window | After window | Evaluated at |
|---|---|---|---|
| `early` | `T − 24 h` → `T` | `T` → `T + 15 min` | first `comparisons.dispatch_due` run after `T + 16 min` |
| `final` | `T − 24 h` → `T` | `T` → `T + 60 min` | first `comparisons.dispatch_due` run after `T + 61 min` |

`comparisons.dispatch_due` runs every minute (beat) and selects successful deployments whose `early_comparison_done_at` / `final_comparison_done_at` is still null and whose evaluation time has passed (deployments older than 48 h are skipped and marked done with verdict `insufficient_data`). Evaluation timing is therefore driven by database state, not by delayed Celery tasks (see [04-SYSTEM-ARCHITECTURE](04-SYSTEM-ARCHITECTURE.md) §5).

If another deployment of the same project finishes inside the after window, the earlier deployment's after window is cut at the next deployment's T (and marked `truncated` in `reasons`). If the before window contains other deployments, it is still used (24 h of history is a stable baseline), but if the previous deployment happened less than 1 h before T, the before window is limited to the period since that previous deployment **only when** that period still has ≥ 20 samples; otherwise the full 24 h is used.

### 9.2 Statistics per window (per monitor)
`samples`, `uptime_pct`, `error_rate` (= 1 − uptime), `avg_ms`, `p50_ms`, `p95_ms`, `p99_ms`, `status_codes` distribution.

### 9.3 Rules (evaluated in order; any match → `regressed`)

| Rule ID | Condition | Phase |
|---|---|---|
| `R1_error_rate` | `after.error_rate − before.error_rate ≥ 0.02` (2 percentage points) **and** after has ≥ 3 failed checks | early & final |
| `R2_p95_latency` | `after.p95 ≥ 1.30 × before.p95` **and** `after.p95 − before.p95 ≥ 100 ms` | final only |
| `R3_p50_latency` | `after.p50 ≥ 1.25 × before.p50` **and** `after.p50 − before.p50 ≥ 50 ms` | final only |
| `R4_new_status_codes` | A 5xx status code present in ≥ 5% of after-window checks that was < 1% before | early & final |

- **Insufficient data:** if `before.samples < 20` or `after.samples < 10` (early) / `< 20` (final) → `insufficient_data`.
- **Improved:** no rule fired and (`after.p95 ≤ 0.8 × before.p95` or `after.error_rate ≤ before.error_rate − 0.02`).
- **Unchanged:** otherwise.
- Platform defaults live in `comparisons/rules.py` and are covered by table-driven tests; per-project overrides are stored in `projects.regression_thresholds` (`NULL` falls back to defaults) and editable via `PATCH /projects/{project_id}`.

> Why simple thresholds instead of statistical tests? With 15–60 samples per window, ratio + absolute-difference thresholds are easy to explain to users ("p95 rose from 210 ms to 640 ms") and have predictable false-positive behaviour. Both conditions (relative **and** absolute) are required to avoid alerting on tiny endpoints (e.g. 20 → 30 ms).

### 9.4 Outcomes
- `early` regressions (R1/R4) open the `performance_regression` incident immediately with severity `critical` (errors are user-facing).
- `final` regressions open (or update) the incident with severity `major` (latency) or `critical` (errors). Dedup key: `performance_regression:<deployment_id>` — one incident per deployment listing all regressed monitors in `incident_events`.
- The deployment's displayed verdict is the worst final verdict among its monitors (`regressed` > `unchanged` > `improved` > `insufficient_data`), or `pending` before the final evaluation.

### 9.5 Monitor baseline (for display and verification)
`baseline(monitor) = p50/p95/error_rate over the last 7 days excluding hours that overlapped open incidents`, recomputed hourly from rollups and cached in Redis (`baseline:<monitor_id>`, TTL 1 h). Requires ≥ 50 samples, otherwise "Learning baseline…".

## 10. Fix verification window

For a verified-fix evaluation (see [09-GITHUB-INTEGRATION](09-GITHUB-INTEGRATION.md) §7.4), for each monitor linked to the incident (the incident's monitor, or all regressed monitors for regression incidents), over `T_fix → T_fix + 60 min`:
- `verified` if samples ≥ 20, zero `monitor_down` incidents opened, `error_rate ≤ baseline.error_rate + 0.01`, and `p95 ≤ 1.2 × pre-incident baseline p95`.
- `not_verified` if samples ≥ 20 and any condition fails.
- `inconclusive` otherwise (with reason).

## 11. SSL certificate monitoring

- Applies to `https` monitors with `ssl_check_enabled`. Hourly sweep enqueues `checks.run_ssl_check` for monitors with `next_ssl_check_at <= now()`; after each check `next_ssl_check_at = now() + 12 h`. URL changes set it to `now()`.
- Procedure: netguard validation and pinned IP (same as HTTP), TCP connect (5 s), TLS handshake with SNI = hostname and verification against certifi, read the peer certificate (`cryptography.x509`) — on verification failure, repeat the handshake without verification **only to read** certificate details for display, and mark `is_valid=false` with the error.
- Record issuer, subject, SANs, serial, validity and `days_remaining = floor((not_after − now)/1 day)`.
- Notifications at thresholds 30/14/7/3/1 days: send when `days_remaining ≤ threshold < last_notified_threshold` (per serial number; a renewed certificate resets the state).
- Incidents: `ssl_expiring` (major) when `days_remaining < 7`; `ssl_invalid` (critical) when invalid or expired. Both resolve automatically when a later check is valid with ≥ 7 days remaining.

## 12. Ad-hoc test checks

`POST /projects/{id}/monitors/test` runs the same pipeline **synchronously in the API process** with a hard limit of `min(timeout_ms, 15 s)`, stores nothing, and returns the `CheckResult`. Rate limited to 10/min per user and 30/min per organization. All SSRF protections apply.

## 13. Performance and operations

- Target: 99% of checks start within 30 s of `scheduled_at` (PRD AC-10.1). Track `checks.late` log events and Celery queue length (`redis LLEN checks`) — alert if queue length > 500 for 5 minutes.
- Scale out by adding `worker-checks` replicas; the dispatcher is safe to run concurrently because of `SKIP LOCKED` (but beat itself stays single).
- Outbound IPs of the check workers are published in the docs page so customers can allow-list them.

## 14. Test requirements (summary)
See [13-TESTING](13-TESTING.md) §3.3: state machine table tests, assertion evaluator tests, status code parser tests, redirect re-validation, DNS rebinding simulation, timeout enforcement with a slow stub server, regression rules table tests, uptime calculation tests, SSL threshold tests.
