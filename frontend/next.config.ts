import type { NextConfig } from "next";

// The dashboard calls the AegisOps API through /api (same origin: no CORS, no API address in the browser).
const API = process.env.AEGISOPS_API_URL ?? "http://127.0.0.1:8100";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  // the Docker image sets NEXT_OUTPUT=standalone; `next start` keeps the default output
  output: process.env.NEXT_OUTPUT === "standalone" ? "standalone" : undefined,
  poweredByHeader: false,
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API}/api/:path*` }];
  },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Referrer-Policy", value: "no-referrer" },
        ],
      },
    ];
  },
};

export default nextConfig;
