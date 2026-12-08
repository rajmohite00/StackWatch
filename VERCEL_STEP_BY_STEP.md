# 🚀 Vercel Deployment - STEP BY STEP (EXACT STEPS)

## **STEP 1: Go to Vercel**
- Open: https://vercel.com
- Sign in with GitHub (if not already)

---

## **STEP 2: Import Project**
- Click **"Add New"** (top right)
- Click **"Project"**

---

## **STEP 3: Select Repository**
- Find: **rajmohite00/StackWatch**
- Click on it

---

## **STEP 4: Import Settings**

You'll see a form. Fill it like this:

### **Vercel Team**
- Leave as: **"raj mohite's projects"**

### **Project Name**
- Change to: **stackwatch-frontend** (NOT stackwatch)

### **Root Directory**
- **IMPORTANT**: Change from `./` to **`Frontend`**
- This is KEY!

### **Framework Preset**
- Select: **Next.js**

---

## **STEP 5: Environment Variables**

**IMPORTANT: DO NOT use Import .env button**

Instead, click **"+ Add More"** and do this:

### **Variable 1:**
- Key field: Clear it, type: `API_INTERNAL_URL`
- Value field: `https://stackwatch-api-vp3h.onrender.com`
- Click **"+ Add More"**

### **Variable 2:**
- Key field: Clear it, type: `NEXT_PUBLIC_APP_NAME`
- Value field: `StackWatch`
- Click **"+ Add More"**

### **Variable 3:**
- Key field: Clear it, type: `NEXT_PUBLIC_DOCS_URL`
- Value field: `https://stackwatch.vercel.app/docs`

---

## **STEP 6: Deploy**
- Click the **"Deploy"** button
- Wait 3-5 minutes

---

## **STEP 7: Get Your URL**
After deployment, you'll see your frontend URL:
```
https://stackwatch-frontend-xxxxxx.vercel.app
```

Copy this URL.

---

## **STEP 8: Update Backend**

Go back to Render:
1. Click on **stackwatch-api** service
2. Go to **Environment**
3. Find `PUBLIC_APP_URL`
4. Change to your Vercel URL: `https://stackwatch-frontend-xxxxxx.vercel.app`
5. Click **"Save"**
6. It will auto-redeploy

---

## **DONE! 🎉**

Your app is now live:
- Frontend: https://stackwatch-frontend-xxxxxx.vercel.app
- Backend: https://stackwatch-api-vp3h.onrender.com

Both connected and working!
