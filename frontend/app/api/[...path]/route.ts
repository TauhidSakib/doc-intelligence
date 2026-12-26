/**
 * Backend-for-frontend proxy. The browser calls same-origin /api/*, and this server adds the API key
 * and forwards to the FastAPI service on the internal network. The key never reaches the
 * browser, and the API port does not need to be exposed publicly.
 */
import { NextRequest } from "next/server";

export const dynamic = "force-dynamic";
const BACKEND = process.env.API_INTERNAL_URL || "http://localhost:8000";
const KEY = process.env.API_KEY || "change-me-dev-key";
const PASS_REQ = ["content-type", "accept"];
const PASS_RES = ["content-type", "content-disposition", "cache-control"];

async function forward(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  const { path } = await ctx.params;
  if (path.some((p) => p === ".." || p.includes("/"))) return new Response("bad path", { status: 400 });
  const url = `${BACKEND}/api/${path.map(encodeURIComponent).join("/")}${req.nextUrl.search}`;
  const headers = new Headers({ "X-API-Key": KEY });
  for (const h of PASS_REQ) { const v = req.headers.get(h); if (v) headers.set(h, v); }
  const init: RequestInit & { duplex?: "half" } = { method: req.method, headers, cache: "no-store" };
  if (!["GET", "HEAD"].includes(req.method)) { init.body = req.body; init.duplex = "half"; }  // stream uploads
  try {
    const r = await fetch(url, init);
    const out = new Headers();
    for (const h of PASS_RES) { const v = r.headers.get(h); if (v) out.set(h, v); }
    return new Response(r.body, { status: r.status, headers: out });
  } catch {
    return Response.json({ detail: "backend unavailable" }, { status: 502 });
  }
}

export { forward as GET, forward as POST, forward as PATCH, forward as DELETE };
