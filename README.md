# StackWatch

**24/7 Website & API Monitoring, Incident Alerting, Deployment Correlation, and AI Root-Cause Platform.**

Live App: [https://stack-watch-n1.vercel.app/](https://stack-watch-n1.vercel.app/)

---

## Why StackWatch?

A browser only checks a URL when someone manually opens it. **StackWatch** continuously monitors your websites, APIs, and TLS/SSL certificates in the background, alerts your team the moment an outage happens, links failures to recent GitHub/Vercel deployments, and uses AI to analyze root causes and propose code fixes.

---

## Key Features

- **Website & API Monitoring:** Scheduled HTTP/HTTPS & API endpoint checks (`GET`, `POST`, custom headers, request body, assertions, latency thresholds, multi-region support).
- **Bulk Website Route Discovery:** Scan a website URL to auto-discover pages and create multiple monitors in one click.
- **TLS / SSL Certificate Monitoring:** Tracks certificate expiry, issuer, subject, serial number, SANs, and remaining days before expiration.
- **90-Day Uptime & Latency Analytics:** 24h / 7d / 30d / 90d uptime metrics, p50/p95 latency charts, and hourly rollups.
- **Incident Management & Smart Alerts:** Automatic incident opening, 5-minute burst cooldown, `[RESOLVED]` recovery notices, and Email / Slack / Discord / Webhook channels (with automatic workspace owner email fallback).
- **Maintenance Windows:** Schedule planned maintenance without triggering false alerts or hurting SLA uptime.
- **GitHub Integration & Deployment Correlation:** Auto-syncs deployments from GitHub (`deployment_status`, `workflow_run`, `push`) and correlates incidents with recent deploys.
- **AI Root-Cause Analysis & Code Suggestions:** Generates ranked hypotheses with evidence citations and optional source-backed code fix diffs & GitHub PR proposals.
- **Public Status Pages & Reports:** Shareable unauthenticated `/status/[slug]` pages for clients, plus downloadable PDF, CSV, and JSON reports.
- **Security & RBAC:** Argon2id password hashing, optional TOTP 2FA, CSRF protection, strict CORS, rate limiting, security headers, and organization role-based access control + audit logs.

---

## Tech Stack

| Layer | Technologies |
| --- | --- |
| **Frontend** | Next.js 15 (App Router), React, TypeScript, Tailwind CSS, TanStack React Query, Recharts, Vitest |
| **Backend** | FastAPI, Python, SQLAlchemy, Alembic, Celery, PostgreSQL (Supabase), Redis (Upstash) |
| **Integrations & AI** | GitHub Apps (Core + Code Access), OpenAI-compatible / Groq / Anthropic LLM adapters, SMTP / Brevo / Resend |
| **Deployment** | Vercel (Frontend), Render (Backend API + background scheduler) |

---

## Project Structure

```text
StackWatch/
├── Backend/          # FastAPI modular monolith, Celery tasks, DB models, pytest suite
├── Frontend/         # Next.js 15 App Router UI, Light/Dark themes, responsive dashboard
├── MD_Files/         # Product, architecture, and API documentation
├── scripts/          # Helper & deployment scripts
└── render.yaml       # Render deployment blueprint
```

---

## Local Development Setup

### 1. Backend (FastAPI)

```powershell
cd Backend
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```

Run backend unit tests & checks:

```powershell
cd Backend
.\.venv\Scripts\pytest.exe tests/unit/ -q
.\.venv\Scripts\ruff.exe check app tests
```

### 2. Frontend (Next.js)

```powershell
cd Frontend
npm install
npm run dev
```

Open [http://localhost:3000](http://localhost:3000) in your browser.

Run frontend checks:

```powershell
cd Frontend
npm run typecheck
npm run lint
npx vitest run
```

---

## Security Notes

- Never commit `.env` files or `.pem` private keys (`Backend/.secrets/` is git-ignored).
- Production secrets (`SECRET_KEY`, `ENCRYPTION_KEYS`, `DATABASE_URL`, `SMTP_PASSWORD`, GitHub App secrets, and `LLM_API_KEY`) are configured via environment variables and Render Secret Files.
