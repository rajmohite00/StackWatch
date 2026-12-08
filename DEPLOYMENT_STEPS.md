# 🚀 StackWatch Deployment Guide — Step by Step

**Current Status**: ✅ All backend configuration complete. Ready for deployment.

---

## 📋 Deployment Overview

```
┌─────────────────────────────────────────────────────────────┐
│          FREE DEPLOYMENT ARCHITECTURE                       │
├─────────────────────────────────────────────────────────────┤
│                                                              │
│  ┌──────────────────┐           ┌──────────────────┐       │
│  │  Vercel Frontend │◄─────────►│  Render Backend  │       │
│  │  (Next.js)       │  HTTPS    │  (FastAPI)       │       │
│  │  FREE TIER       │           │  FREE TIER       │       │
│  └──────────────────┘           └────────┬─────────┘       │
│                                           │                 │
│                    ┌──────────┬───────────┴────────┐        │
│                    │          │                    │        │
│                    ▼          ▼                    ▼        │
│              ┌────────┐  ┌────────┐          ┌────────┐    │
│              │Database│  │  Redis │          │  SMTP  │    │
│              │Supabase│  │ Upstash│          │ Gmail  │    │
│              │FREE    │  │ FREE   │          │ FREE   │    │
│              └────────┘  └────────┘          └────────┘    │
│                                                              │
└─────────────────────────────────────────────────────────────┘
```

---

## 🎯 STEP 1: Commit Current Changes

Before deployment, commit all changes to avoid losing work:

```bash
cd c:\Users\Admin\Desktop\StackWatch
git add .
git commit -m "chore: finalize production configuration for Render/Vercel deployment"
git push origin main
```

**What was configured:**
- ✅ `render.yaml` with IPv4 Supabase database URL
- ✅ Dockerfile with multi-process startup script
- ✅ `start_all.sh` for uvicorn + celery worker + celery beat
- ✅ All production environment variables validated
- ✅ LLM_PROVIDER set to empty (disabled)
- ✅ GitHub webhook secret set to production value

---

## 🎯 STEP 2: Deploy Backend to Render (5-7 minutes)

### 2a. Create Render Account & Link GitHub

1. Go to **https://render.com**
2. Sign up with GitHub (or create account)
3. Connect your GitHub account to Render
4. Click **"New +"** → **"Blueprint"**

### 2b. Deploy from render.yaml

1. Select repository: **rajmohite00/StackWatch**
2. Select branch: **main**
3. Render will auto-detect `render.yaml` in root
4. Click **"Deploy"**

### 2c. Monitor Deployment

1. Wait for build to complete (3-5 minutes)
2. Watch logs for:
   ```
   [start_all] Running Alembic migrations...
   [start_all] Starting Celery worker...
   [start_all] Starting Celery beat...
   [start_all] Starting uvicorn on port 8000...
   ```

### 2d. Get Backend URL

After deployment succeeds:
- Your backend URL will be: `https://stackwatch-api-xxxx.onrender.com`
- Copy this URL (you'll need it for frontend)
- Test health endpoint: `https://stackwatch-api-xxxx.onrender.com/api/v1/health/live`
  - Should return: `{"status":"alive"}`

---

## 🎯 STEP 3: Keep Backend Alive (Free Tier)

Render's free tier spins down after 15 minutes of inactivity. Use UptimeRobot to prevent this:

### 3a. Create UptimeRobot Ping

1. Go to **https://uptimerobot.com**
2. Sign up for free account
3. Click **"Add New Monitor"** → **HTTP(s)**
4. Configure:
   - **Monitor Type**: HTTP(s)
   - **URL**: `https://stackwatch-api-xxxx.onrender.com/api/v1/health/live`
   - **Monitoring Interval**: Every 5 minutes (free tier)
5. Click **"Create Monitor"**

This will ping your backend every 5 minutes to keep it alive.

---

## 🎯 STEP 4: Deploy Frontend to Vercel (3-5 minutes)

### 4a. Create Vercel Account & Link GitHub

1. Go to **https://vercel.com**
2. Sign up with GitHub
3. Click **"Add New..."** → **"Project"**

### 4b. Import Project

1. Select repository: **rajmohite00/StackWatch**
2. Under **"Root Directory"**: Select **Frontend**
3. Under **"Framework Preset"**: Select **Next.js**

### 4c. Set Environment Variables

Add these in the **Environment Variables** section:

```
API_INTERNAL_URL = https://stackwatch-api-xxxx.onrender.com
NEXT_PUBLIC_APP_NAME = StackWatch
NEXT_PUBLIC_DOCS_URL = https://stackwatch.vercel.app/docs
```

### 4d. Deploy

1. Click **"Deploy"**
2. Wait for build to complete (2-3 minutes)
3. After success, you'll get your frontend URL: `https://stackwatch-xxxx.vercel.app`

---

## 🎯 STEP 5: Connect Frontend & Backend

### 5a. Update Backend's PUBLIC_APP_URL

Go back to Render dashboard:
1. Click on **stackwatch-api** service
2. Go to **"Environment"** tab
3. Find `PUBLIC_APP_URL` and update to: `https://stackwatch-xxxx.vercel.app`
4. Click **"Save"** (service will auto-redeploy)

### 5b. Test Connection

1. Open your frontend: `https://stackwatch-xxxx.vercel.app`
2. Navigate to **Login/Signup**
3. Try to sign up with an email
4. You should see the signup form accept input (backend is responding)

---

## 🎯 STEP 6: Test Key Features

### Test 1: User Signup & Email
1. Sign up with test email
2. Check Gmail inbox for verification email
3. Click verification link
4. Should be able to log in

### Test 2: Dashboard
1. Log in successfully
2. Navigate to Dashboard
3. All pages should load quickly (< 1 second)
4. Should see smooth transitions between pages

### Test 3: GitHub Integration
1. Go to **Settings** → **GitHub Integration**
2. Click **"Connect GitHub"**
3. Should redirect to GitHub OAuth flow
4. After authorization, should see your GitHub repos

### Test 4: Monitoring Check
1. Go to **Dashboard** → **Add Status Page**
2. Add a website (e.g., stackwatch.vercel.app)
3. Should start monitoring and show status

---

## ⚠️ Troubleshooting

### Backend won't start (Render logs show error)

**Problem**: Database connection error
```
psycopg.OperationalError: connection is bad
```

**Solution**:
- Check `DATABASE_URL` in render.yaml is using IPv4 format: `db.xxx.supabase.co`
- Not IPv6: `2406:da1c:61c:d602:a1b3:d46c:28f:8368`

**How to fix**:
1. Go to Supabase: https://app.supabase.com
2. Settings → Database → Connection Pooler
3. Copy the IPv4 connection string
4. Update `DATABASE_URL` in render.yaml
5. Commit and push
6. Click "Retry" in Render

---

### Frontend loads but can't connect to backend

**Problem**: API requests fail with CORS error

**Solution**:
- Make sure `API_INTERNAL_URL` in Vercel matches your Render backend URL exactly
- Both must use HTTPS
- Example: `https://stackwatch-api-9xyz.onrender.com`

**How to fix**:
1. Copy exact backend URL from Render
2. Update in Vercel environment variables
3. Redeploy frontend

---

### Email not sending

**Problem**: Signup verification email not received

**Solution**:
- Gmail SMTP password in render.yaml must be 16-character **App Password** (not login password)
- Create App Password: https://myaccount.google.com/apppasswords

**How to verify**:
1. Check `.env` file
2. `SMTP_PASSWORD` should be 16 characters with spaces: `xxxx xxxx xxxx xxxx`
3. If using regular Gmail password, it won't work

---

## 📊 Cost Summary

| Service | Tier | Cost | Notes |
|---------|------|------|-------|
| **Render (Backend)** | Free Web Service | $0 | 1 service, auto-sleep after 15 min |
| **Vercel (Frontend)** | Free Hobby | $0 | Unlimited bandwidth |
| **Supabase (Database)** | Free | $0 | 500MB storage, 2GB bandwidth/month |
| **Upstash (Redis)** | Free | $0 | 10,000 commands/day |
| **Gmail (Email)** | Free | $0 | Unlimited (via SMTP) |
| **UptimeRobot** | Free | $0 | 50 monitors, 5-min interval |
| **TOTAL** | | **$0** | ✅ 100% Free |

---

## 🔄 After Deployment: Monitoring & Maintenance

### Daily Checks
- Monitor backend health: `https://stackwatch-api-xxxx.onrender.com/api/v1/health/live`
- UptimeRobot dashboard should show 100% uptime

### Weekly Checks
- Review Render logs for errors
- Check Supabase usage (500MB storage limit)
- Check Upstash Redis usage (10K commands/day limit)

### Monthly Maintenance
- Review performance metrics in Vercel
- Backup any important data from Supabase
- Monitor free tier quotas

---

## 🚨 Important Reminders

✅ **Backend Free Tier**:
- ONE free Web Service (you have 1)
- Requires UptimeRobot ping every 5 min to prevent sleep-down
- 100 hours/month resource limit (plenty for hobby project)

✅ **Database Limits**:
- Supabase: 500MB storage, 2GB bandwidth/month (usually enough)
- Upstash: 10K commands/day (usually enough for hobby)

✅ **Frontend**:
- Vercel free tier: unlimited bandwidth, unlimited deployments
- Auto-deploys on GitHub push to `main` branch

✅ **Custom Domain** (optional later):
- Render: $7/month
- Vercel: FREE custom domain if you own it
- Supabase: Setup included

---

## 📞 Need Help?

1. **Render Issues**: Check Render logs → Settings → Redeploy
2. **Vercel Issues**: Check Vercel deployments → View logs
3. **Backend Errors**: Check `/api/v1/health` endpoint
4. **Email Not Working**: Verify SMTP credentials in render.yaml
5. **Database Connection**: Verify DATABASE_URL uses IPv4 format

---

**STATUS**: 🟢 Ready to deploy!

Next steps:
1. ✅ Commit changes
2. ✅ Deploy to Render
3. ✅ Deploy to Vercel
4. ✅ Setup UptimeRobot
5. ✅ Test all features
6. ✅ Share with team/users
