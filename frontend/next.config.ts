import type { NextConfig } from "next";
import { PHASE_DEVELOPMENT_SERVER } from "next/constants";

const BACKEND = "http://127.0.0.1:8000";

// On Vercel, vercel.json sends /api and /mcp to the Python service. `next dev` has no such
// routing, so it passes them on itself, and the browser sees one address in both cases.
export default function config(phase: string): NextConfig {
  if (phase !== PHASE_DEVELOPMENT_SERVER) return {};
  return {
    compress: false, // compressing would hold back the streamed answer
    experimental: { proxyTimeout: 120_000 }, // a turn can be longer than the default 30 s
    rewrites: async () => [
      { source: "/api/:path*", destination: `${BACKEND}/api/:path*` },
      { source: "/mcp", destination: `${BACKEND}/mcp` },
    ],
  };
}
