// Health passthrough for the sidebar (the backend's /health is public and holds no secrets).
export const dynamic = "force-dynamic";
const BACKEND = process.env.API_INTERNAL_URL || "http://localhost:8000";

export async function GET() {
  try {
    const r = await fetch(`${BACKEND}/health`, { cache: "no-store" });
    return new Response(r.body, { status: r.status, headers: { "content-type": "application/json" } });
  } catch {
    return Response.json({ status: "down" }, { status: 502 });
  }
}
