import { API_URL, authHeaders } from "@/lib/api";

// Whether a scan is running right now (only one runs at a time). Details only for its owner.
export async function GET() {
  try {
    const response = await fetch(`${API_URL}/v1/scans/active`, { cache: "no-store", headers: await authHeaders() });
    return new Response(await response.text(), { status: response.status, headers: { "content-type": "application/json" } });
  } catch {
    return Response.json({ detail: `Cannot reach the dashboard API at ${API_URL}` }, { status: 502 });
  }
}
