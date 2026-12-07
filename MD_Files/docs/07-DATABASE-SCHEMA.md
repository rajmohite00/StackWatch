# 07 — Database Schema

> **Database:** PostgreSQL 16 · **ORM:** SQLAlchemy 2.0 · **Migrations:** Alembic
> **Related:** [06-BACKEND-GUIDE](06-BACKEND-GUIDE.md) §5 and §12 · [10-MONITORING-ENGINE](10-MONITORING-ENGINE.md) · [12-SECURITY](12-SECURITY.md)

## 1. Conventions

| Topic | Rule |
|---|---|
| Table names | `snake_case`, plural (`monitors`, `check_results`) |
| Column names | `snake_case`; foreign keys `<entity>_id`; booleans `is_*`/`has_*` or clear adjectives (`enabled`); timestamps `*_at` |
| Primary keys | `id UUID DEFAULT gen_random_uuid()` unless stated; high-volume tables use `BIGINT GENERATED ALWAYS AS IDENTITY` |
| Timestamps | `timestamptz`, UTC. `created_at NOT NULL DEFAULT now()`, `updated_at NOT NULL DEFAULT now()` (updated by SQLAlchemy `onupdate`) |
| Soft delete | `deleted_at timestamptz NULL` on `users`, `organizations`, `projects`, `monitors`; unique constraints use partial indexes `WHERE deleted_at IS NULL` |
| Tenant column | Every organization-owned table has `organization_id` (denormalized where it simplifies isolation queries) |
| Enums | PostgreSQL enum types named `<entity>_<field>` (e.g. `monitor_type`) |
| JSON | `jsonb` only; validated by Pydantic before write |
| Encrypted fields | `bytea` columns suffixed `_encrypted`, Fernet tokens via `core/crypto.py` |
| Secrets/tokens | Only hashes stored (`*_hash`, SHA-256 hex) — never plaintext |
| Foreign keys | `ON DELETE CASCADE` for owned children; `ON DELETE SET NULL` for optional references (e.g. actor user) |
| Extensions | `pgcrypto`, `citext` |

## 2. Entity-relationship diagram

```mermaid
erDiagram
    users ||--o{ user_sessions : has
    users ||--o{ email_tokens : has
    users ||--o{ memberships : has
    organizations ||--o{ memberships : has
    organizations ||--o{ invitations : has
    organizations ||--o{ projects : owns
    organizations ||--o{ github_installations : links
    github_installations ||--o{ repositories : contains
    repositories ||--o{ projects : "connected to"
    projects ||--o{ project_deploy_tokens : has
    projects ||--o| code_access_grants : has
    projects ||--o{ monitors : has
    monitors ||--o{ check_results : produces
    monitors ||--o{ check_rollups_hourly : aggregates
    monitors ||--o{ ssl_checks : has
    projects ||--o{ deployments : has
    deployments ||--o{ deployment_comparisons : has
    monitors ||--o{ deployment_comparisons : "compared in"
    projects ||--o{ incidents : has
    incidents ||--o{ incident_events : has
    incidents ||--o{ ai_analyses : has
    ai_analyses ||--o{ ai_feedback : has
    ai_analyses ||--o{ code_suggestions : produces
    code_suggestions ||--o| pull_request_proposals : has
    organizations ||--o{ notification_channels : has
    notification_channels ||--o{ notification_deliveries : has
    projects ||--o{ reports : has
    organizations ||--o{ audit_logs : records
```

## 3. Tables

Notation: **PK** primary key, **FK** foreign key, **U** unique, **NN** not null. All tables include `created_at` and, where they are mutable, `updated_at` — listed explicitly below.

### 3.1 Identity and tenancy

#### `users`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| id | uuid | PK | |
| email | citext | NN | Unique among non-deleted users (partial unique index) |
| password_hash | text | NN | Argon2id encoded string |
| full_name | varchar(120) | NN | |
| email_verified_at | timestamptz | | |
| totp_enabled | boolean | NN default false | RFC 6238 TOTP 2FA enabled flag |
| totp_secret_encrypted | bytea | | Fernet-encrypted Base32 TOTP secret |
| totp_pending_secret_encrypted | bytea | | Pending setup secret prior to confirmation |
| totp_enabled_at | timestamptz | | |
| is_active | boolean | NN default true | Operators can disable |
| last_login_at | timestamptz | | |
| created_at, updated_at | timestamptz | NN | |
| deleted_at | timestamptz | | |

Indexes: `ux_users_email_active (email) WHERE deleted_at IS NULL`.

#### `user_recovery_codes`
| Column | Type | Constraints |
|---|---|---|
| id | uuid | PK |
| user_id | uuid | FK → users.id CASCADE, NN |
| code_hash | char(64) | NN |
| used_at | timestamptz | |
| created_at | timestamptz | NN |

Index: `ix_recovery_codes_user_id (user_id)`.

#### `user_sessions`
| Column | Type | Constraints |
|---|---|---|
| id | uuid | PK |
| user_id | uuid | FK → users.id CASCADE, NN |
| token_hash | char(64) | NN, U |
| ip_address | inet | |
| user_agent | varchar(512) | |
| created_at | timestamptz | NN |
| last_seen_at | timestamptz | NN |
| expires_at | timestamptz | NN (created_at + 30 days) |
| revoked_at | timestamptz | |

Indexes: `ix_user_sessions_user_id (user_id)`, `ix_user_sessions_expires_at (expires_at)`.

#### `email_tokens`
| Column | Type | Constraints |
|---|---|---|
| id | uuid | PK |
| user_id | uuid | FK → users.id CASCADE, NN |
| purpose | enum `email_token_purpose` (`verify_email`, `reset_password`) | NN |
| token_hash | char(64) | NN, U |
| expires_at | timestamptz | NN |
| used_at | timestamptz | |
| created_at | timestamptz | NN |

Index: `ix_email_tokens_user_purpose (user_id, purpose)`.

#### `organizations`
| Column | Type | Constraints |
|---|---|---|
| id | uuid | PK |
| name | varchar(80) | NN |
| slug | varchar(48) | NN; regex `^[a-z0-9](?:[a-z0-9-]{1,46}[a-z0-9])$` |
| is_personal | boolean | NN default false |
| limits | jsonb | NN default `{}` (overrides of defaults in PRD §6) |
| plan_tier | enum `plan_tier` (`free`,`pro`,`team`) | NN default `free` |
| billing_status | varchar(24) | NN default `active` |
| billing_email | varchar(254) | |
| stripe_customer_id | varchar(120) | |
| stripe_subscription_id | varchar(120) | |
| current_period_end | timestamptz | |
| created_by_user_id | uuid | FK → users.id SET NULL |
| created_at, updated_at | timestamptz | NN |
| deleted_at | timestamptz | |

Index: `ux_organizations_slug_active (slug) WHERE deleted_at IS NULL`.

#### `memberships`
| Column | Type | Constraints |
|---|---|---|
| id | uuid | PK |
| organization_id | uuid | FK → organizations.id CASCADE, NN |
| user_id | uuid | FK → users.id CASCADE, NN |
| role | enum `membership_role` (`owner`,`admin`,`member`,`viewer`) | NN |
| created_at, updated_at | timestamptz | NN |

Constraints: `uq_memberships_org_user (organization_id, user_id)`. Index: `ix_memberships_user_id (user_id)`.

#### `invitations`
| Column | Type | Constraints |
|---|---|---|
| id | uuid | PK |
| organization_id | uuid | FK → organizations.id CASCADE, NN |
| email | citext | NN |
| role | membership_role | NN (cannot be `owner`) |
| token_hash | char(64) | NN, U |
| invited_by_user_id | uuid | FK → users.id SET NULL |
| expires_at | timestamptz | NN (7 days) |
| accepted_at, revoked_at | timestamptz | |
| created_at | timestamptz | NN |

Index: `ux_invitations_pending (organization_id, email) WHERE accepted_at IS NULL AND revoked_at IS NULL`.

### 3.2 Projects and GitHub

#### `github_installations`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| id | uuid | PK | |
| organization_id | uuid | FK → organizations.id CASCADE, NN | |
| app_kind | enum `github_app_kind` (`core`,`code_access`) | NN | |
| github_installation_id | bigint | NN | |
| account_login | varchar(100) | NN | |
| account_type | varchar(20) | NN | `User` / `Organization` |
| account_github_id | bigint | NN | |
| repository_selection | varchar(10) | NN | `all` / `selected` |
| permissions | jsonb | NN | As reported by GitHub |
| suspended_at | timestamptz | | |
| installed_by_user_id | uuid | FK → users.id SET NULL | |
| created_at, updated_at | timestamptz | NN | |
| removed_at | timestamptz | | Set on uninstall |

Constraint: `uq_github_installations_app_install (app_kind, github_installation_id)` — an installation belongs to one StackWatch organization.
Index: `ix_github_installations_org (organization_id)`.

#### `repositories`
| Column | Type | Constraints |
|---|---|---|
| id | uuid | PK |
| organization_id | uuid | FK → organizations.id CASCADE, NN |
| github_repo_id | bigint | NN |
| full_name | varchar(200) | NN (`owner/name`) |
| default_branch | varchar(255) | NN |
| is_private | boolean | NN |
| html_url | varchar(500) | NN |
| is_archived | boolean | NN default false |
| core_installation_id | uuid | FK → github_installations.id SET NULL |
| code_installation_id | uuid | FK → github_installations.id SET NULL |
| created_at, updated_at | timestamptz | NN |
| removed_at | timestamptz | Set when no linked installation covers it any more |

Constraint: `uq_repositories_org_github_repo (organization_id, github_repo_id)`.
Note: one row per repository per organization; the two installation columns record which apps currently cover it.

#### `projects`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| id | uuid | PK | |
| organization_id | uuid | FK → organizations.id CASCADE, NN | |
| name | varchar(80) | NN | |
| slug | varchar(48) | NN | |
| description | varchar(500) | | |
| production_url | varchar(2048) | | Informational; monitors hold actual URLs |
| environment | varchar(40) | NN default `production` | Matches GitHub deployment `environment` |
| repository_id | uuid | FK → repositories.id SET NULL | |
| deployment_source | enum `deployment_source_mode` (`github_deployments`,`workflow_runs`,`push_to_branch`,`api_only`) | NN default `api_only` | |
| deployment_branch | varchar(255) | | For `push_to_branch` |
| deployment_workflow_name | varchar(255) | | For `workflow_runs` |
| ai_enabled | boolean | NN default true | |
| public_status_enabled | boolean | NN default false | Phase 11.3 public status page toggle |
| public_status_slug | varchar(64) | | Globally unique URL slug across active projects |
| public_status_title | varchar(120) | | Optional public display header |
| public_status_description | varchar(500) | | Optional public status subtitle/notice |
| regression_thresholds | jsonb | | Phase 11.8 per-project regression threshold overrides (`NULL` = platform defaults) |
| created_at, updated_at | timestamptz | NN | |
| deleted_at | timestamptz | | |

Index: `ux_projects_org_slug_active (organization_id, slug) WHERE deleted_at IS NULL`, `ux_projects_public_status_slug_active (public_status_slug) WHERE deleted_at IS NULL AND public_status_slug IS NOT NULL`, `ix_projects_repository_id (repository_id)`.

#### `project_deploy_tokens`
| Column | Type | Constraints |
|---|---|---|
| id | uuid | PK |
| organization_id | uuid | FK → organizations.id CASCADE, NN |
| project_id | uuid | FK → projects.id CASCADE, NN |
| name | varchar(80) | NN |
| token_prefix | char(8) | NN, U |
| token_hash | char(64) | NN |
| created_by_user_id | uuid | FK → users.id SET NULL |
| last_used_at, revoked_at | timestamptz | |
| created_at | timestamptz | NN |

#### `maintenance_windows`
| Column | Type | Constraints |
|---|---|---|
| id | uuid | PK |
| organization_id | uuid | FK → organizations.id CASCADE, NN |
| project_id | uuid | FK → projects.id CASCADE, NN |
| title | varchar(120) | NN |
| reason | varchar(500) | |
| monitor_ids | uuid[] | NULL = all monitors in project |
| starts_at, ends_at | timestamptz | NN (`ends_at > starts_at`) |
| created_by_user_id | uuid | FK → users.id SET NULL |
| created_at, updated_at | timestamptz | NN |

Index: `ix_maintenance_windows_project_time (project_id, starts_at, ends_at)`.

#### `code_access_grants`
| Column | Type | Constraints |
|---|---|---|
| id | uuid | PK |
| organization_id | uuid | FK → organizations.id CASCADE, NN |
| project_id | uuid | FK → projects.id CASCADE, NN |
| repository_id | uuid | FK → repositories.id CASCADE, NN |
| scope | enum `code_access_scope` (`read`,`read_write`) | NN |
| granted_by_user_id | uuid | FK → users.id SET NULL |
| granted_at | timestamptz | NN |
| revoked_by_user_id | uuid | FK → users.id SET NULL |
| revoked_at | timestamptz | |
| created_at, updated_at | timestamptz | NN |

Index: `ux_code_access_grants_active (project_id) WHERE revoked_at IS NULL` — at most one active grant per project.

### 3.3 Monitoring

#### `monitors`
| Column | Type | Constraints | Notes |
|---|---|---|---|
| id | uuid | PK | |
| organization_id | uuid | FK → organizations.id CASCADE, NN | |
| project_id | uuid | FK → projects.id CASCADE, NN | |
| name | varchar(80) | NN | |
| type | enum `monitor_type` (`http`,`api`) | NN | |
| url | varchar(2048) | NN | Validated by netguard |
| method | enum `http_method` (`GET`,`HEAD`,`POST`,`PUT`,`PATCH`,`OPTIONS`) | NN default `GET` | `http` monitors: GET/HEAD only |
| request_headers_encrypted | bytea | | JSON list of `{name, value}` encrypted |
| request_body_encrypted | bytea | | ≤ 10 KB plaintext |
| expected_status_codes | varchar(100) | NN | e.g. `200-299,304` |
| assertions | jsonb | NN default `[]` | See [10-MONITORING-ENGINE](10-MONITORING-ENGINE.md) §5 |
| interval_seconds | integer | NN, CHECK in (60,300,900,1800,3600) | |
| timeout_ms | integer | NN default 10000, CHECK 1000–30000 | |
| failure_threshold | smallint | NN default 2, CHECK 1–5 | |
| recovery_threshold | smallint | NN default 2, CHECK 1–5 | |
| latency_threshold_ms | integer | | `degraded` above this |
| follow_redirects | boolean | NN default true | Max 5 hops |
| ssl_check_enabled | boolean | NN default true | |
| regions | text[] | NN default `{us-east}` | Phase 11.6 configured check worker regions |
| status | enum `monitor_status` (`active`,`paused`) | NN default `active` | |
| current_state | enum `monitor_state` (`up`,`down`,`degraded`,`unknown`) | NN default `unknown` | |
| consecutive_failures | integer | NN default 0 | |
| consecutive_successes | integer | NN default 0 | |
| last_checked_at | timestamptz | | |
| next_check_at | timestamptz | NN | |
| next_ssl_check_at | timestamptz | | |
| created_at, updated_at | timestamptz | NN | |
| deleted_at | timestamptz | | |

Indexes: `ix_monitors_due (next_check_at) WHERE status='active' AND deleted_at IS NULL`, `ix_monitors_project (project_id)`, `ix_monitors_org (organization_id)`, `ix_monitors_ssl_due (next_ssl_check_at) WHERE ssl_check_enabled AND deleted_at IS NULL`.

#### `check_results` (partitioned)
`PARTITION BY RANGE (checked_at)`; daily partitions named `check_results_pYYYYMMDD`.

| Column | Type | Constraints | Notes |
|---|---|---|---|
| id | bigint identity | PK part | |
| checked_at | timestamptz | PK part, NN | Partition key |
| monitor_id | uuid | NN, FK → monitors.id CASCADE | FKs from partitioned tables are supported in PG16 |
| organization_id | uuid | NN | Denormalized (no FK, for speed) |
| scheduled_at | timestamptz | NN | |
| region | varchar(32) | NN default `us-east` | Worker region executing this probe |
| in_maintenance | boolean | NN default false | True when active maintenance window suppressed incidents/uptime |
| attempt | smallint | NN default 1 | 1 = scheduled, 2+ = confirmation |
| success | boolean | NN | |
| status_code | smallint | | |
| response_time_ms | integer | | Total |
| dns_ms, connect_ms, tls_ms, ttfb_ms | integer | | Phases |
| response_size_bytes | integer | | |
| resolved_ip | inet | | |
| error_kind | enum `check_error_kind` | | See [10-MONITORING-ENGINE](10-MONITORING-ENGINE.md) §7 |
| error_message | varchar(500) | | Sanitized |
| assertion_failures | jsonb | | List of failed assertions |
| response_snippet | text | | ≤ 2 KB, redacted, only on failure |

PK: `(id, checked_at)`. Indexes: `ix_check_results_monitor_time (monitor_id, checked_at DESC)`, `ix_check_results_monitor_region_time (monitor_id, region, checked_at DESC)` (created per partition automatically).

#### `check_rollups_hourly`
| Column | Type | Constraints |
|---|---|---|
| monitor_id | uuid | PK part, FK → monitors.id CASCADE |
| bucket_start | timestamptz | PK part |
| organization_id | uuid | NN |
| total_count | integer | NN |
| success_count | integer | NN |
| avg_ms, p50_ms, p95_ms, p99_ms, min_ms, max_ms | integer | |
| status_code_counts | jsonb | NN (e.g. `{"200": 58, "502": 2}`) |
| error_kind_counts | jsonb | NN |

Index: PK covers queries by monitor and time range.

#### `ssl_checks`
| Column | Type | Constraints |
|---|---|---|
| id | uuid | PK |
| monitor_id | uuid | FK → monitors.id CASCADE, NN |
| organization_id | uuid | NN |
| hostname | varchar(253) | NN |
| checked_at | timestamptz | NN |
| is_valid | boolean | NN |
| validation_error | varchar(300) | |
| issuer | varchar(300) | |
| subject | varchar(300) | |
| san | jsonb | |
| serial_number | varchar(100) | |
| not_before, not_after | timestamptz | |
| days_remaining | integer | |
| last_notified_threshold | smallint | Lowest threshold (30/14/7/3/1) already notified for this certificate serial |
| created_at | timestamptz | NN |

Index: `ix_ssl_checks_monitor_time (monitor_id, checked_at DESC)`. Retention: 90 days, latest always kept.

### 3.4 Deployments

#### `deployments`
| Column | Type | Constraints |
|---|---|---|
| id | uuid | PK |
| organization_id | uuid | FK → organizations.id CASCADE, NN |
| project_id | uuid | FK → projects.id CASCADE, NN |
| repository_id | uuid | FK → repositories.id SET NULL |
| source | enum `deployment_source` (`github_deployment`,`workflow_run`,`push`,`api`) | NN |
| external_id | varchar(100) | NN (GitHub deployment/run ID, push `after` SHA, or client-provided ID) |
| environment | varchar(40) | NN |
| status | enum `deployment_status` (`pending`,`in_progress`,`success`,`failure`,`error`,`inactive`) | NN |
| commit_sha | char(40) | |
| commit_message | varchar(1000) | First 1,000 chars |
| commit_author | varchar(200) | |
| ref | varchar(255) | |
| html_url | varchar(500) | |
| started_at | timestamptz | NN |
| finished_at | timestamptz | |
| early_comparison_done_at | timestamptz | Set by `comparisons.evaluate_deployment` (phase `early`) |
| final_comparison_done_at | timestamptz | Set after phase `final` |
| created_at, updated_at | timestamptz | NN |

Constraint: `uq_deployments_project_source_external (project_id, source, external_id)`. Index: `ix_deployments_project_finished (project_id, finished_at DESC)`, `ix_deployments_commit_sha (project_id, commit_sha)`, `ix_deployments_comparison_due (finished_at) WHERE status = 'success' AND final_comparison_done_at IS NULL` (used by `comparisons.dispatch_due`).

#### `deployment_comparisons`
| Column | Type | Constraints |
|---|---|---|
| id | uuid | PK |
| organization_id | uuid | NN |
| deployment_id | uuid | FK → deployments.id CASCADE, NN |
| monitor_id | uuid | FK → monitors.id CASCADE, NN |
| phase | enum `comparison_phase` (`early`,`final`) | NN |
| before_start, before_end, after_start, after_end | timestamptz | NN |
| before_stats | jsonb | NN (`{samples, uptime_pct, error_rate, avg_ms, p50_ms, p95_ms, p99_ms, status_codes}`) |
| after_stats | jsonb | NN |
| verdict | enum `comparison_verdict` (`improved`,`unchanged`,`regressed`,`insufficient_data`) | NN |
| reasons | jsonb | NN default `[]` (rule IDs that fired) |
| evaluated_at | timestamptz | NN |

Constraint: `uq_comparisons_deploy_monitor_phase (deployment_id, monitor_id, phase)`.

### 3.5 Incidents

#### `incidents`
| Column | Type | Constraints |
|---|---|---|
| id | uuid | PK |
| organization_id | uuid | FK → organizations.id CASCADE, NN |
| project_id | uuid | FK → projects.id CASCADE, NN |
| monitor_id | uuid | FK → monitors.id SET NULL |
| deployment_id | uuid | FK → deployments.id SET NULL (suspected/linked deployment) |
| type | enum `incident_type` (`monitor_down`,`performance_regression`,`ssl_expiring`,`ssl_invalid`,`deployment_failed`) | NN |
| severity | enum `incident_severity` (`critical`,`major`,`minor`) | NN |
| status | enum `incident_status` (`open`,`acknowledged`,`resolved`) | NN |
| title | varchar(200) | NN |
| summary | varchar(2000) | |
| dedup_key | varchar(200) | NN (e.g. `monitor_down:<monitor_id>`) |
| opened_at | timestamptz | NN |
| acknowledged_at | timestamptz | |
| acknowledged_by_user_id | uuid | FK → users.id SET NULL |
| resolved_at | timestamptz | |
| resolved_by_user_id | uuid | FK → users.id SET NULL |
| resolution | enum `incident_resolution` (`auto`,`manual`) | |
| created_at, updated_at | timestamptz | NN |

Indexes: `ux_incidents_dedup_unresolved (dedup_key) WHERE status <> 'resolved'`, `ix_incidents_org_status_opened (organization_id, status, opened_at DESC)`, `ix_incidents_project_opened (project_id, opened_at DESC)`.

#### `incident_events`
| Column | Type | Constraints |
|---|---|---|
| id | bigint identity | PK |
| incident_id | uuid | FK → incidents.id CASCADE, NN |
| kind | varchar(50) | NN (`opened`, `check_failed`, `check_failures_summarized`, `deployment_correlated`, `acknowledged`, `note_added`, `analysis_requested`, `analysis_completed`, `analysis_failed`, `analysis_skipped_limit`, `notification_sent`, `suggestion_created`, `pull_request_created`, `checks_completed`, `verification_completed`, `severity_changed`, `resolved`, `reopened`) |
| actor_user_id | uuid | FK → users.id SET NULL |
| data | jsonb | NN default `{}` |
| created_at | timestamptz | NN |

Index: `ix_incident_events_incident_time (incident_id, created_at)`.

### 3.6 AI and code suggestions

#### `ai_analyses`
| Column | Type | Constraints |
|---|---|---|
| id | uuid | PK |
| organization_id | uuid | FK → organizations.id CASCADE, NN |
| incident_id | uuid | FK → incidents.id CASCADE, NN |
| status | enum `job_status` (`queued`,`running`,`completed`,`failed`) | NN |
| trigger | enum `analysis_trigger` (`auto`,`manual`) | NN |
| requested_by_user_id | uuid | FK → users.id SET NULL |
| used_source_code | boolean | NN default false |
| provider | varchar(40) | |
| model | varchar(100) | |
| prompt_version | varchar(20) | NN |
| evidence | jsonb | Snapshot of the redacted evidence bundle |
| result | jsonb | Validated `RootCauseAnalysis` |
| validation_warnings | jsonb | NN default `[]` |
| error_code | varchar(60) | |
| input_tokens, output_tokens | integer | |
| started_at, completed_at | timestamptz | |
| created_at, updated_at | timestamptz | NN |

Index: `ix_ai_analyses_incident (incident_id, created_at DESC)`, `ix_ai_analyses_org_created (organization_id, created_at)` (daily limit counting).

#### `ai_feedback`
| Column | Type | Constraints |
|---|---|---|
| id | uuid | PK |
| analysis_id | uuid | FK → ai_analyses.id CASCADE, NN |
| user_id | uuid | FK → users.id CASCADE, NN |
| rating | enum `feedback_rating` (`helpful`,`not_helpful`) | NN |
| comment | varchar(1000) | |
| created_at | timestamptz | NN |

Constraint: `uq_ai_feedback_analysis_user (analysis_id, user_id)`.

#### `code_suggestions`
| Column | Type | Constraints |
|---|---|---|
| id | uuid | PK |
| organization_id | uuid | FK → organizations.id CASCADE, NN |
| analysis_id | uuid | FK → ai_analyses.id CASCADE, NN |
| incident_id | uuid | FK → incidents.id CASCADE, NN |
| repository_id | uuid | FK → repositories.id CASCADE, NN |
| hypothesis_index | smallint | NN |
| status | enum `suggestion_status` (`generating`,`ready`,`rejected`,`pr_created`,`failed`,`stale`) | NN |
| base_sha | char(40) | NN |
| files | jsonb | `[{path, original_content_sha, hunks, additions, deletions}]` |
| unified_diff | text | |
| diff_sha256 | char(64) | |
| rationale | text | |
| risk | enum `risk_level` (`low`,`medium`,`high`) | |
| confidence | enum `confidence_level` (`low`,`medium`,`high`) | |
| test_suggestions | jsonb | NN default `[]` |
| failure_reason | varchar(60) | e.g. `forbidden_path`, `snippet_not_found`, `too_large`, `validation_failed` |
| requested_by_user_id | uuid | FK → users.id SET NULL |
| rejected_by_user_id | uuid | FK → users.id SET NULL |
| created_at, updated_at | timestamptz | NN |

Index: `ix_code_suggestions_incident (incident_id)`.

#### `pull_request_proposals`
| Column | Type | Constraints |
|---|---|---|
| id | uuid | PK |
| organization_id | uuid | FK → organizations.id CASCADE, NN |
| code_suggestion_id | uuid | FK → code_suggestions.id CASCADE, NN, U |
| approved_by_user_id | uuid | FK → users.id SET NULL, NN at insert |
| approved_at | timestamptz | NN |
| approved_diff_sha256 | char(64) | NN |
| branch_name | varchar(255) | NN |
| status | enum `pr_status` (`creating`,`open`,`merged`,`closed`,`failed`) | NN |
| github_pr_number | integer | |
| github_pr_url | varchar(500) | |
| head_sha | char(40) | |
| checks_status | enum `pr_checks_status` (`none`,`pending`,`success`,`failure`) | NN default `none` |
| merge_commit_sha | char(40) | |
| verification_status | enum `verification_status` (`not_started`,`pending`,`verified`,`not_verified`,`inconclusive`) | NN default `not_started` |
| verification_deployment_id | uuid | FK → deployments.id SET NULL (deployment containing the merge commit) |
| verification_window_ends_at | timestamptz | deployment finish + 60 min; read by `suggestions.dispatch_due_verifications` |
| verification_details | jsonb | NN default `{}` |
| error_code | varchar(60) | |
| created_at, updated_at | timestamptz | NN |

Index: `ix_pr_proposals_repo_number (github_pr_number)` plus lookup by `head_sha` for check events: `ix_pr_proposals_head_sha (head_sha)`.

#### `error_events`
| Column | Type | Constraints |
|---|---|---|
| id | uuid | PK |
| organization_id | uuid | FK → organizations.id CASCADE, NN |
| project_id | uuid | FK → projects.id CASCADE, NN |
| environment | varchar(40) | NN default `production` |
| release_sha | varchar(64) | |
| exception_type | varchar(120) | NN |
| message | varchar(1000) | NN (redacted) |
| stacktrace | text | redacted, capped at 16 KB |
| frames | jsonb | NN default `[]` (`[{filename, function, lineno, context_line}]`) |
| tags | jsonb | NN default `{}` (redacted) |
| request_path | varchar(500) | query secrets stripped |
| fingerprint | varchar(64) | NN (SHA-256 grouping hash) |
| occurred_at | timestamptz | NN |
| created_at | timestamptz | NN |

Indexes: `ix_error_events_project_occurred (project_id, occurred_at DESC)`, `ix_error_events_org_created (organization_id, created_at DESC)`. Retention: 30 days.

### 3.7 Notifications, reports, audit, webhooks

#### `notification_channels`
| Column | Type | Constraints |
|---|---|---|
| id | uuid | PK |
| organization_id | uuid | FK → organizations.id CASCADE, NN |
| type | enum `channel_type` (`email`,`discord`,`slack`,`webhook`) | NN |
| name | varchar(80) | NN |
| config_encrypted | bytea | NN (email: `{recipients: [{email, confirmed_at, confirm_token_hash}]}` — members auto-confirmed; discord/slack: `{webhook_url}`; webhook: `{webhook_url, signing_secret?}`) |
| config_preview | varchar(200) | NN (masked, e.g. `a***@example.com +2`, `discord.com/api/webhooks/…/****`, `hooks.slack.com/services/…/****`, or `https://example.com/webhooks/…`) |
| events | text[] | NN |
| project_ids | uuid[] | NULL = all projects |
| enabled | boolean | NN default true |
| created_by_user_id | uuid | FK → users.id SET NULL |
| created_at, updated_at | timestamptz | NN |

#### `notification_deliveries`
| Column | Type | Constraints |
|---|---|---|
| id | uuid | PK |
| organization_id | uuid | NN |
| channel_id | uuid | FK → notification_channels.id CASCADE, NN |
| event_type | varchar(50) | NN |
| incident_id | uuid | FK → incidents.id SET NULL |
| dedup_key | varchar(200) | NN |
| status | enum `delivery_status` (`queued`,`sent`,`failed`,`throttled`) | NN |
| attempts | smallint | NN default 0 |
| last_error | varchar(500) | |
| sent_at | timestamptz | |
| created_at, updated_at | timestamptz | NN |

Constraint: `uq_deliveries_channel_dedup (channel_id, dedup_key)`. Index: `ix_deliveries_org_created (organization_id, created_at DESC)`. Retention 90 days.

#### `reports`
| Column | Type | Constraints |
|---|---|---|
| id | uuid | PK |
| organization_id | uuid | FK → organizations.id CASCADE, NN |
| project_id | uuid | FK → projects.id CASCADE, NN |
| type | enum `report_type` (`uptime`,`incidents`,`deployments`) | NN |
| format | enum `report_format` (`csv`,`json`,`pdf`) | NN |
| range_start, range_end | timestamptz | NN |
| status | job_status | NN |
| content | bytea | ≤ 10 MB |
| content_type | varchar(50) | |
| size_bytes | integer | |
| requested_by_user_id | uuid | FK → users.id SET NULL |
| expires_at | timestamptz | NN (created + 7 days) |
| created_at, completed_at | timestamptz | |

#### `audit_logs`
| Column | Type | Constraints |
|---|---|---|
| id | bigint identity | PK |
| organization_id | uuid | FK → organizations.id SET NULL (kept after org deletion for 1 year) |
| actor_type | enum `actor_type` (`user`,`system`,`github`,`deploy_token`) | NN |
| actor_user_id | uuid | FK → users.id SET NULL |
| action | varchar(80) | NN (e.g. `pull_request.created`) |
| target_type | varchar(50) | |
| target_id | varchar(100) | |
| ip_address | inet | |
| user_agent | varchar(512) | |
| request_id | varchar(64) | |
| metadata | jsonb | NN default `{}` (no secrets) |
| created_at | timestamptz | NN |

Indexes: `ix_audit_logs_org_time (organization_id, created_at DESC)`, `ix_audit_logs_action (action)`. The application DB role has `INSERT, SELECT` only on this table in production (see [12-SECURITY](12-SECURITY.md) §9).

#### `github_webhook_deliveries`
| Column | Type | Constraints |
|---|---|---|
| id | bigint identity | PK |
| delivery_id | varchar(64) | NN, U (`X-GitHub-Delivery`) |
| app_kind | github_app_kind | NN |
| event | varchar(50) | NN |
| action | varchar(50) | |
| github_installation_id | bigint | |
| payload | jsonb | NN |
| status | enum `webhook_status` (`received`,`processed`,`ignored`,`failed`) | NN |
| error | varchar(500) | |
| received_at | timestamptz | NN |
| processed_at | timestamptz | |

Retention: 14 days (payloads may contain commit messages).

### 3.8 PostgreSQL Row-Level Security (Phase 11.2)

- **Application runtime role:** `stackwatch_app` (`NOLOGIN`, `NOBYPASSRLS`) receives `SELECT, INSERT, UPDATE, DELETE` on tenant application tables and `SELECT, INSERT` only on `audit_logs` (preserving append-only immutability at the DB grant layer).
- **Transaction-scoped GUCs (`set_local`):**
  - `app.current_org_id` — active tenant UUID bound by FastAPI dependencies (`deps.py`) once membership/resource ownership is verified.
  - `app.current_user_id` — authenticated user UUID bound by `get_auth_context`.
  - `app.rls_bypass` — `'on'` strictly for background maintenance/system tasks outside tenant request scope.
- **Helper function:** `public.app_has_org_access(target_org_id uuid)` (`STABLE SECURITY DEFINER`, `SET search_path = public`) returns `true` when `app.rls_bypass = 'on'`, when `target_org_id = nullif(current_setting('app.current_org_id', true), '')::uuid`, or (when `app.current_org_id` is unset/empty) when `memberships` links `(target_org_id, nullif(current_setting('app.current_user_id', true), '')::uuid)`.
- **Covered tables:** `organizations`, `memberships`, `audit_logs`, `incident_events`, `ai_feedback`, and all 21 additional `organization_id` tenant tables (`ai_analyses`, `check_results` + partitions, `check_rollups_hourly`, `code_access_grants`, `code_suggestions`, `deployment_comparisons`, `deployments`, `error_events`, `github_installations`, `incidents`, `invitations`, `maintenance_windows`, `monitors`, `notification_channels`, `notification_deliveries`, `project_deploy_tokens`, `projects`, `pull_request_proposals`, `reports`, `repositories`, `ssl_checks`).

## 4. Retention summary (enforced by `maintenance.retention_cleanup`)

| Data | Retention |
|---|---|
| `check_results` | 30 days (drop daily partitions) |
| `check_rollups_hourly` | 13 months |
| `ssl_checks` | 90 days (latest per monitor kept) |
| `github_webhook_deliveries` | 14 days |
| `notification_deliveries` | 90 days |
| `error_events` | 30 days |
| `reports.content` | 7 days (row kept, content nulled) |
| `user_sessions` | 30 days after expiry/revocation |
| `email_tokens` | 7 days after expiry/use |
| `audit_logs` | 1 year |
| Source-file excerpts inside `ai_analyses.evidence` | Removed within 24 h of code access revocation; otherwise 90 days, then evidence snippets are replaced with `[expired]` |
| Soft-deleted projects/monitors | Hard-deleted after 30 days |

## 5. Seed data (development only)

`uv run python -m app.scripts.seed` creates: user `dev@stackwatch.local` (password from `SEED_USER_PASSWORD` env, default only in development), organization `acme`, project `Demo Shop` with two monitors pointing at the local `mock-target` service in Docker Compose, sample deployments, one resolved and one open incident, and a completed analysis from the `fake` LLM provider. The seed script refuses to run when `APP_ENV=production`.
