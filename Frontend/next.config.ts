import path from "path";
import type { NextConfig } from "next";

// Render backend that /api/v1/* is proxied to (same-origin cookies, no CORS).
const BACKEND_URL = (
  process.env.API_INTERNAL_URL ||
  process.env.NEXT_PUBLIC_API_URL ||
  "https://stackwatch-api.onrender.com"
).replace(/\/+$/, "");

const nextConfig: NextConfig = {
  output: "standalone",

  // Proxy API calls through Vercel so auth cookies are first-party on the app domain.
  async rewrites() {
    return [
      {
        source: "/api/v1/:path*",
        destination: `${BACKEND_URL}/api/v1/:path*`,
      },
    ];
  },
  outputFileTracingRoot: path.join(__dirname),
  
  // Performance optimizations
  productionBrowserSourceMaps: false,
  compress: true,
  generateEtags: true,
  poweredByHeader: false,
  
  // Image optimization
  images: {
    minimumCacheTTL: 60,
    formats: ["image/webp", "image/avif"],
  },

  // Headers for caching
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          {
            key: "X-DNS-Prefetch-Control",
            value: "on",
          },
          {
            key: "X-UA-Compatible",
            value: "IE=edge",
          },
          {
            key: "X-Content-Type-Options",
            value: "nosniff",
          },
          {
            key: "X-Frame-Options",
            value: "DENY",
          },
          {
            key: "Referrer-Policy",
            value: "strict-origin-when-cross-origin",
          },
          {
            key: "Permissions-Policy",
            value: "camera=(), microphone=(), geolocation=()",
          },
        ],
      },
    ];
  },
};

export default nextConfig;
