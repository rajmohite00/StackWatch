# Deploy to Vercel using CLI (Bypasses UI Bug)

## Step 1: Install Vercel CLI

```bash
npm install -g vercel
```

## Step 2: Login to Vercel

```bash
vercel login
```

Enter your email and verify.

## Step 3: Deploy

```bash
cd c:\Users\Admin\Desktop\StackWatch\Frontend
vercel --prod
```

Follow prompts:
- Set up and deploy? **Y**
- Which scope? **Select your account**
- Link to existing project? **N**
- Project name? **stackwatch-web**
- Directory? **Press Enter** (current directory)
- Want to modify settings? **N**

## Step 4: Set Environment Variables

After deployment:

```bash
vercel env add NEXT_PUBLIC_API_URL production
```

Enter: `https://stackwatch-api-vp3h.onrender.com`

Then redeploy:

```bash
vercel --prod
```

## Done! 

You'll get your production URL. The CLI bypasses the UI bug completely.
