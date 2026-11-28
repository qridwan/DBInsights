import { API_URL, authHeaders } from "@/lib/api";

// Proxies "Run AI scan" to the dashboard API, as the signed-in user. The API itself rejects
// anyone who isn't an administrator (a real API cost per click, not just a filesystem risk).
export async function POST(request: Request, { params }: { params: Promise<{ scanId: string }> }) {
  const { scanId } = await params;
  const body = await request.text();
  try {
    const response = await fetch(`${API_URL}/v1/scans/${encodeURIComponent(scanId)}/ai-scan`, {
      method: "POST",
      cache: "no-store",
      headers: { ...(await authHeaders()), "content-type": "application/json" },
      body,
    });
    return new Response(await response.text(), { status: response.status, headers: { "content-type": "application/json" } });
  } catch {
    return Response.json({ detail: `Cannot reach the dashboard API at ${API_URL}` }, { status: 502 });
  }
}
