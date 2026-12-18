import { API_URL, authHeaders } from "@/lib/api";

// The AI-scan providers usable right now (key configured, or local server reachable).
export async function GET() {
  try {
    const response = await fetch(`${API_URL}/v1/ai-providers`, { cache: "no-store", headers: await authHeaders() });
    return new Response(await response.text(), { status: response.status, headers: { "content-type": "application/json" } });
  } catch {
    return Response.json({ detail: `Cannot reach the dashboard API at ${API_URL}` }, { status: 502 });
  }
}
