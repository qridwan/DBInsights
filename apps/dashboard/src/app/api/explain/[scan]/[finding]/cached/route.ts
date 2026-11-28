import { API_URL, authHeaders } from "@/lib/api";

// The already-saved explanation for this finding, or 404 — never generates one, never calls the
// model, so the frontend can check this on every page load for free.
export async function GET(_request: Request, { params }: { params: Promise<{ scan: string; finding: string }> }) {
  const { scan, finding } = await params;
  try {
    const response = await fetch(
      `${API_URL}/v1/scans/${encodeURIComponent(scan)}/findings/${encodeURIComponent(finding)}/explanation/cached`,
      { cache: "no-store", headers: await authHeaders() },
    );
    return new Response(await response.text(), { status: response.status, headers: { "content-type": "application/json" } });
  } catch {
    return Response.json({ detail: `Cannot reach the dashboard API at ${API_URL}` }, { status: 502 });
  }
}
