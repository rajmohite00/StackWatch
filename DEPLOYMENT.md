# StackWatch — Deployment Guide

This guide walks you through deploying **StackWatch** (Frontend + Backend + Celery) to free-tier cloud platforms.

---

## Architecture Overview

- **Frontend**: Next.js 15 (App Router) → Deploy to **Vercel Free**
- **Backend**: FastAPI + Celery (Worker + Beat) → Deploy to **Render Free**
- **Database**: PostgreSQL → **Supabase Free** (500 MB, auto-pause after 1 week inactivity)
- **Redis**: → **Upstash Free** (10K commands/day)
- **Email**: Gmail SMTP (free, requires App Password)

---

## Step 1: Prepare External Services

### 1.1 — Supabase PostgreSQL (Database)

1. Go to [supabase.com](https://supabase.com) → **New Project**
2. Set a strong password, choose a region (closest to you)
3. Wait 2-3 minutes for provisioning
4. Go to **Settings** → **Database** → **Connection String** → **URI** (Session Pooler mode)
5. Copy the connection string:
   ```
   postgresql://postgres.xxxxx:password@aws-0-region.pooler.supabase.com:6543/postgres
   ```
6. Convert to psycopg format (replace `postgresql://` with `postgresql+psycopg://`):
   ```
   postgresql+psycopg://postgres.xxxxx:password@aws-0-region.pooler.supabase.com:6543/postgres
   ```
7. Save this as `DATABASE_URL` for later.

### 1.2 — Upstash Redis (Cache & Celery Broker)

1. Go to [console.upstash.com](https://console.upstash.com) → **Create Database**
2. Choose a name (e.g., `stackwatch-redis`), select a region, enable **TLS**
3. Copy the **Redis URL** from the dashboard:
   ```
   rediss://default:xxxxx@region.upstash.io:6380
   ```
4. Use this URL for **both** `REDIS_URL` and `CELERY_BROKER_URL`.

### 1.3 — Gmail SMTP (Email Notifications)

1. Enable **2-Step Verification** on your Gmail account (required for App Passwords)
2. Go to [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords)
3. Create an App Password for "Mail" → Copy the 16-character password (e.g., `abcd efgh ijkl mnop`)
4. Save these for later:
   ```
   SMTP_USERNAME=your-email@gmail.com
   SMTP_PASSWORD=abcdefghijklmnop    (remove spaces)
   EMAIL_FROM="StackWatch <your-email@gmail.com>"
   ```

### 1.4 — Generate Encryption Key

Run this in your terminal to generate a Fernet encryption key:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Save the output as `ENCRYPTION_KEYS` for later (e.g., `dGVzdC1lbmNyeXB0aW9uLWtleS0zMi1ieXRlcy1sb25nPQ==`).

---

## Step 2: Deploy Backend to Render (Free)

### 2.1 — Push to GitHub

```bash
cd C:\Users\Admin\Desktop\StackWatch
git add -A
git commit -m "feat: add deployment configs for Render + Vercel"
git push origin main
```

### 2.2 — Connect Render to GitHub

1. Go to [dashboard.render.com](https://dashboard.render.com) → **New** → **Blueprint**
2. Connect your GitHub account and select the **StackWatch** repository
3. Render will auto-detect `render.yaml` and show **1 Web Service** (stackwatch-api)

### 2.3 — Set Environment Variables

Before deploying, go to **Environment Variables** and set:

| Key | Value (from Step 1) |
|-----|---------------------|
| `DATABASE_URL` | `postgresql+psycopg://...` (from Supabase) |
| `REDIS_URL` | `rediss://...` (from Upstash) |
| `CELERY_BROKER_URL` | Same as `REDIS_URL` |
| `ENCRYPTION_KEYS` | (generated in Step 1.4) |
| `SMTP_USERNAME` | `your-email@gmail.com` |
| `SMTP_PASSWORD` | (16-char Gmail App Password) |
| `EMAIL_FROM` | `"StackWatch <your-email@gmail.com>"` |
| `PUBLIC_APP_URL` | `https://your-frontend.vercel.app` (you'll get this in Step 3) |

**Optional** (GitHub App — skip if you don't need GitHub integration):
- `GITHUB_APP_ID`, `GITHUB_APP_SLUG`, `GITHUB_APP_CLIENT_ID`, `GITHUB_APP_CLIENT_SECRET`, `GITHUB_WEBHOOK_SECRET`

### 2.4 — Deploy

Click **Apply** → Render will build the Docker image and start `uvicorn + celery worker + celery beat` together in one free container.

**First deploy takes 5-10 minutes** (Render Free tier builds slowly).

### 2.5 — Verify Health Endpoint

Once deployed, your backend URL will be: `https://stackwatch-api.onrender.com` (or similar).

Test it:
```bash
curl https://stackwatch-api.onrender.com/api/v1/health/live
```

Expected response:
```json
{"status":"ok"}
```

---

## Step 3: Deploy Frontend to Vercel (Free)

### 3.1 — Connect Vercel to GitHub

1. Go to [vercel.com](https://vercel.com) → **New Project**
2. Import your GitHub **StackWatch** repository
3. Vercel auto-detects Next.js — keep default settings
4. **Framework Preset**: Next.js
5. **Root Directory**: `Frontend`

### 3.2 — Set Environment Variables

Before deploying, add these environment variables in Vercel:

| Key | Value |
|-----|-------|
| `API_INTERNAL_URL` | `https://stackwatch-api.onrender.com` (your Render backend URL) |
| `NEXT_PUBLIC_APP_NAME` | `StackWatch` |
| `NEXT_PUBLIC_DOCS_URL` | `https://your-frontend.vercel.app/docs` (your own frontend URL) |

### 3.3 — Deploy

Click **Deploy** → Vercel will build and deploy in ~2 minutes.

Your frontend URL will be: `https://stackwatch.vercel.app` (or similar).

### 3.4 — Update Backend PUBLIC_APP_URL

Go back to **Render** → **stackwatch-api** → **Environment** → Edit `PUBLIC_APP_URL`:

```
PUBLIC_APP_URL=https://stackwatch.vercel.app
```

Then click **Save Changes** → Render will restart the backend.

---

## Step 4: Keep Backend Alive (Prevent Free-Tier Sleep)

Render Free tier **spins down after 15 minutes of inactivity**. To prevent this, ping the health endpoint every 5 minutes:

### Option A: UptimeRobot (Free)

1. Go to [uptimerobot.com](https://uptimerobot.com) → **Add New Monitor**
2. **Monitor Type**: HTTP(s)
3. **Friendly Name**: StackWatch Health
4. **URL**: `https://stackwatch-api.onrender.com/api/v1/health/live`
5. **Monitoring Interval**: 5 minutes
6. Click **Create Monitor**

### Option B: Cron-job.org (Free)

1. Go to [cron-job.org](https://cron-job.org) → **Create Cronjob**
2. **Title**: StackWatch Keep-Alive
3. **URL**: `https://stackwatch-api.onrender.com/api/v1/health/live`
4. **Schedule**: Every 5 minutes
5. Save

---

## Step 5: Run Database Migrations (First Time Only)

Migrations run automatically on container startup via `scripts/start_all.sh`, but if you need to run manually:

1. Go to Render → **stackwatch-api** → **Shell** (top right)
2. Run:
   ```bash
   python -m alembic upgrade head
   ```

---

## Step 6: Create First User & Organization

1. Open your deployed frontend: `https://stackwatch.vercel.app`
2. Click **Sign Up**
3. Create an account (email verification email will be sent via Gmail SMTP)
4. Verify your email
5. Create your first organization & project

---

## Step 7: Monitor Logs

### Backend Logs (Render)
Go to **Render** → **stackwatch-api** → **Logs** → You'll see:
- `[start_all] Starting Celery worker...`
- `[start_all] Starting Celery beat...`
- `[start_all] Starting uvicorn...`

All three processes run in one container.

### Frontend Logs (Vercel)
Go to **Vercel** → **Deployments** → **[Latest]** → **Functions** → View logs for each API route.

---

## Troubleshooting

### Backend won't start
- Check **Render Logs** for errors
- Verify `DATABASE_URL` and `REDIS_URL` are correct
- Ensure `ENCRYPTION_KEYS` is a valid base64 Fernet key

### Frontend can't reach backend
- Check `API_INTERNAL_URL` in Vercel matches your Render backend URL exactly
- Ensure Render backend is **not sleeping** (ping it first)

### Emails not sending
- Verify Gmail App Password is correct (16 chars, no spaces)
- Check `SMTP_USERNAME` is your full Gmail address
- Ensure 2-Step Verification is enabled on your Gmail account

### Celery tasks not running
- Check Render logs — you should see `[start_all] Starting Celery worker...`
- Verify `CELERY_BROKER_URL` points to your Upstash Redis URL
- Run `celery -A app.workers.celery_app inspect active` in Render Shell to check active tasks

---

## Costs

| Service | Free Tier Limit | Upgrade Cost |
|---------|----------------|--------------|
| **Render** | 750 hours/month (always-on), spins down after 15 min idle | $7/month for always-on |
| **Vercel** | 100 GB bandwidth, unlimited requests | $20/month Pro (more bandwidth) |
| **Supabase** | 500 MB database, 2 GB transfer | $25/month Pro (8 GB database) |
| **Upstash** | 10K commands/day | $0.20 per 100K commands |
| **Gmail SMTP** | 500 emails/day | Upgrade to SendGrid/Postmark for more |

**Total Free**: $0/month for personal/small team use (~100 monitors, ~1000 checks/day).

---

## Production Checklist

Before going live with real users:

- [ ] Set strong `SECRET_KEY` in Render (Render auto-generates one)
- [ ] Rotate `ENCRYPTION_KEYS` from default example
- [ ] Enable HTTPS-only cookies (`SESSION_COOKIE_SECURE=true` — already set in `render.yaml`)
- [ ] Set up UptimeRobot or Cron-job.org to keep backend alive
- [ ] Configure GitHub App for deployment correlation (optional)
- [ ] Set up LLM provider (OpenAI/Anthropic) for AI root-cause analysis (optional — set `LLM_PROVIDER=openai` and `LLM_API_KEY`)
- [ ] Review rate limits in Supabase/Upstash dashboards

---

## Scaling Beyond Free Tier

When you outgrow the free tier:

1. **Render**: Upgrade to Starter plan ($7/month) for always-on backend
2. **Supabase**: Upgrade to Pro ($25/month) for 8 GB database + no auto-pause
3. **Upstash**: Pay-as-you-go ($0.20 per 100K commands)
4. **Vercel**: Upgrade to Pro ($20/month) for more bandwidth
5. **Email**: Switch to SendGrid (100 emails/day free), Postmark, or AWS SES

---

## Support

- **Documentation**: [stackwatch.example.com/docs](#) (replace with your docs URL)
- **GitHub Issues**: [github.com/your-username/StackWatch/issues](#)
- **Email**: your-email@gmail.com

---

**You're all set!** StackWatch is now live on 100% free infrastructure. 🎉
