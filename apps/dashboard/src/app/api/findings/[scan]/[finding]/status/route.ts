import { API_URL, authHeaders } from "@/lib/api";

// Proxies a triage-status/note update to the dashboard API, as the signed-in user. Any viewer of
// the scan may set it — this is day-to-day dev workflow, not an admin-gated action.
export async function PATCH(request: Request, { params }: { params: Promise<{ scan: string; finding: string }> }) {
  const { scan, finding } = await params;
  const body = await request.text();
  try {
    const response = await fetch(
      `${API_URL}/v1/scans/${encodeURIComponent(scan)}/findings/${encodeURIComponent(finding)}/status`,
      {
        method: "PATCH",
        cache: "no-store",
        headers: { ...(await authHeaders()), "content-type": "application/json" },
        body,
      },
    );
    return new Response(await response.text(), { status: response.status, headers: { "content-type": "application/json" } });
  } catch {
    return Response.json({ detail: `Cannot reach the dashboard API at ${API_URL}` }, { status: 502 });
  }
}
