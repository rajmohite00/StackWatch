# ✅ Quick Deployment Checklist

## PRE-DEPLOYMENT (Do once)

- [ ] **Commit changes**: `git add . && git commit -m "ready for deployment" && git push`
- [ ] **Verify render.yaml**: 
  - [ ] `DATABASE_URL` uses IPv4 (should contain `db.xxx.supabase.co`, not IPv6)
  - [ ] `LLM_PROVIDER` is empty string (not "fake")
  - [ ] `GITHUB_WEBHOOK_SECRET` is set to production value (not "change-me")
  - [ ] All credentials populated (Supabase, Upstash, Gmail)
- [ ] **Verify Dockerfile**: CMD is `["sh", "scripts/start_all.sh"]`
- [ ] **Verify start_all.sh**: Can run migrations, start celery worker/beat, then uvicorn

---

## DEPLOYMENT - BACKEND (5-7 minutes)

1. [ ] Go to **https://render.com**
2. [ ] Sign up with GitHub
3. [ ] Click **"New +"** → **"Blueprint"**
4. [ ] Select: **rajmohite00/StackWatch**
5. [ ] Select branch: **main**
6. [ ] Click **"Deploy"**
7. [ ] Wait for build ✅ (watch logs)
8. [ ] Copy backend URL: `https://stackwatch-api-xxxx.onrender.com`

**Test**: Visit `https://stackwatch-api-xxxx.onrender.com/api/v1/health/live`
- Should show: `{"status":"alive"}`

---

## DEPLOYMENT - UPTIMEROBOT (2 minutes)

1. [ ] Go to **https://uptimerobot.com**
2. [ ] Sign up for free
3. [ ] Click **"Add New Monitor"** → **HTTP(s)**
4. [ ] URL: `https://stackwatch-api-xxxx.onrender.com/api/v1/health/live`
5. [ ] Interval: Every 5 minutes
6. [ ] Click **"Create Monitor"**

---

## DEPLOYMENT - FRONTEND (3-5 minutes)

1. [ ] Go to **https://vercel.com**
2. [ ] Sign up with GitHub
3. [ ] Click **"Add New..."** → **"Project"**
4. [ ] Select: **rajmohite00/StackWatch**
5. [ ] Root Directory: **Frontend**
6. [ ] Framework: **Next.js**
7. [ ] Add Environment Variables:
   ```
   API_INTERNAL_URL = https://stackwatch-api-xxxx.onrender.com
   NEXT_PUBLIC_APP_NAME = StackWatch
   NEXT_PUBLIC_DOCS_URL = https://stackwatch.vercel.app/docs
   ```
8. [ ] Click **"Deploy"**
9. [ ] Wait for build ✅
10. [ ] Copy frontend URL: `https://stackwatch-xxxx.vercel.app`

---

## POST-DEPLOYMENT - CONNECT SERVICES (1 minute)

1. [ ] Go to Render dashboard
2. [ ] Click **stackwatch-api** service
3. [ ] Go to **Environment** tab
4. [ ] Update `PUBLIC_APP_URL` to: `https://stackwatch-xxxx.vercel.app`
5. [ ] Click **"Save"**
6. [ ] Service will auto-redeploy

---

## TESTING (5 minutes)

### Test 1: Frontend Loads
- [ ] Open: `https://stackwatch-xxxx.vercel.app`
- [ ] Should load quickly (< 2 seconds)
- [ ] Should NOT see "Cannot connect to API" error

### Test 2: Signup
- [ ] Go to login/signup page
- [ ] Sign up with test email (e.g., test@gmail.com)
- [ ] Should see verification email in inbox within 30 seconds
- [ ] Click email link
- [ ] Should be able to log in

### Test 3: Dashboard
- [ ] Log in
- [ ] Navigate to Dashboard
- [ ] Add a monitoring check (any website)
- [ ] Should start monitoring (blue status)

### Test 4: GitHub (Optional)
- [ ] Go to Settings → GitHub Integration
- [ ] Click "Connect GitHub"
- [ ] Authorize and check if repos appear

---

## TROUBLESHOOTING

| Problem | Solution |
|---------|----------|
| **Backend won't start** | Check render.yaml DATABASE_URL uses IPv4 format |
| **Frontend loads but API fails** | Verify API_INTERNAL_URL in Vercel matches Render URL |
| **Signup email not sent** | Check SMTP_PASSWORD is 16-char App Password (not login password) |
| **Page takes 3+ seconds to load** | Check UptimeRobot is pinging (backend might be sleeping) |

---

## 🎉 YOU'RE DEPLOYED!

**Congratulations!** Your StackWatch is now live and accessible worldwide 🌍

- 📱 **Frontend**: `https://stackwatch-xxxx.vercel.app`
- 🖥️ **Backend API**: `https://stackwatch-api-xxxx.onrender.com`
- ✅ **Status**: Monitored 24/7 by UptimeRobot

Share your deployment URL with users and start monitoring websites!

---

**Cost**: $0/month (100% Free Tier) 🎊
