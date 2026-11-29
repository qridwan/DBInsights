import { API_URL, authHeaders } from "@/lib/api";

// Proxies a scan's live summary (status, layers, progress) to the dashboard API, as the signed-in
// user. Polled client-side while a scan runs on the backend's own background thread.
export async function GET(_request: Request, { params }: { params: Promise<{ scanId: string }> }) {
  const { scanId } = await params;
  try {
    const response = await fetch(`${API_URL}/v1/scans/${encodeURIComponent(scanId)}`, {
      cache: "no-store",
      headers: await authHeaders(),
    });
    return new Response(await response.text(), { status: response.status, headers: { "content-type": "application/json" } });
  } catch {
    return Response.json({ detail: `Cannot reach the dashboard API at ${API_URL}` }, { status: 502 });
  }
}
