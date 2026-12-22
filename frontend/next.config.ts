import type { NextConfig } from "next";

// API calls go through app/api/[...path]/route.ts, which proxies them to the backend
// (BACKEND_URL, read at run time). The model's key and endpoint live only in the backend.
// Second line of defence against injected content: scripts, styles, frames and requests only
// from this site. Next.js writes small inline scripts and styles, hence 'unsafe-inline'; the
// development server also needs eval, so the policy is for production builds only.
const CSP = [
  "default-src 'self'",
  "script-src 'self' 'unsafe-inline'",
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "font-src 'self' data:",
  "connect-src 'self'",
  "frame-src 'self' blob:",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'self'",
].join("; ");

const nextConfig: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  // No image optimisation: the app serves no user images, and it keeps sharp unused.
  images: { unoptimized: true },
  async headers() {
    return [
      {
        // Pages only: /api responses carry the backend's own headers (the CV viewer is
        // framed by the app itself, so it uses SAMEORIGIN instead of DENY).
        source: "/((?!api/).*)",
        headers: [
          { key: "X-Frame-Options", value: "SAMEORIGIN" },
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "no-referrer" },
          { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
          ...(process.env.NODE_ENV === "production" ? [{ key: "Content-Security-Policy", value: CSP }] : []),
        ],
      },
    ];
  },
};

export default nextConfig;
