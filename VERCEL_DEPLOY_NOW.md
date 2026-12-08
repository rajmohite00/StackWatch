# 🚀 Vercel Deployment - DO THIS NOW

Your backend is live at: **https://stackwatch-api-vp3h.onrender.com** ✅

Now deploy frontend to Vercel:

## 📋 Step-by-Step

### 1. Go to Vercel
- Open: https://vercel.com/dashboard
- Click **"Add New"** → **"Project"**

### 2. Import GitHub Project
- Find: **rajmohite00/StackWatch**
- Click **"Import"**

### 3. Configure
- **Framework Preset**: Next.js
- **Root Directory**: Frontend
- Click **"Configure"** to continue

### 4. Environment Variables
Add these 3 variables:

```
API_INTERNAL_URL = https://stackwatch-api-vp3h.onrender.com
NEXT_PUBLIC_APP_NAME = StackWatch
NEXT_PUBLIC_DOCS_URL = https://stackwatch.vercel.app/docs
```

### 5. Deploy
- Click **"Deploy"**
- Wait 3-5 minutes

### 6. Get Your Frontend URL
After deployment succeeds, you'll see:
```
https://stackwatch-xxxxxx.vercel.app
```

---

## ✅ After Frontend Deploys

Update render.yaml with your Vercel URL:

```yaml
- key: PUBLIC_APP_URL
  value: https://stackwatch-xxxxxx.vercel.app
```

Then commit and redeploy backend:
```bash
git add render.yaml
git commit -m "update: set frontend URL in production config"
git push
# Go to Render and click "Redeploy"
```

---

## 🎯 Final Check

After both are live:
1. Open frontend: https://stackwatch-xxxxxx.vercel.app
2. Try to sign up
3. Should see welcome page
4. Database, email, everything should work ✅

---

**Do Vercel deployment now!** You're almost there 🎉
