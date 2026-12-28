/** @type {import('next').NextConfig} */
// Browser hardening. The app loads nothing from third parties (fonts are self-hosted by next/font, the API
// is same-origin through the /api proxy), so the policy can be tight. Next's hydration scripts are inline,
// hence 'unsafe-inline' for scripts; there is no user HTML rendered anywhere, React escapes all text.
const csp = [
  "default-src 'self'",
  // dev server only: React's dev tooling needs eval; the production build never gets 'unsafe-eval'
  `script-src 'self' 'unsafe-inline'${process.env.NODE_ENV === "production" ? "" : " 'unsafe-eval'"}`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data: blob:",
  "font-src 'self' data:",
  "connect-src 'self'",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join("; ");

// NEXT_PUBLIC_DEMO=1 builds the static read-only demo for GitHub Pages (no server, so no headers or API proxy).
const demo = process.env.NEXT_PUBLIC_DEMO === "1";
const demoConfig = {
  output: "export",
  basePath: process.env.NEXT_PUBLIC_BASE_PATH || "",
  trailingSlash: true,
  images: { unoptimized: true },
  reactStrictMode: true,
  poweredByHeader: false,
};

const nextConfig = {
  output: "standalone",
  reactStrictMode: true,
  poweredByHeader: false,
  async headers() {
    return [{ source: "/(.*)", headers: [
      { key: "Content-Security-Policy", value: csp },
      { key: "X-Content-Type-Options", value: "nosniff" },
      { key: "X-Frame-Options", value: "DENY" },
      { key: "Referrer-Policy", value: "no-referrer" },
      { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), payment=()" },
      { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
      { key: "Strict-Transport-Security", value: "max-age=31536000; includeSubDomains" },
    ] }];
  },
};
export default demo ? demoConfig : nextConfig;
