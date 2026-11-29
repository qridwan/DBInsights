"use client";

import { useEffect, useRef, useState } from "react";
import { Icon } from "@/components/ui/icons";
import { layerInfo, SCAN_LAYER_TO_SOURCE } from "@/lib/ui";
import type { AiScanSummary } from "@/lib/api";

const POLL_MS = 700;

export interface ScanProgressItem {
  layer: string;
  seconds: number;
}

export interface ScanPollState {
  status: "running" | "ok" | "failed" | null;
  layers: string[];
  progress: ScanProgressItem[];
  error: string | null;
}

/** Polls `GET /api/scans/{id}` while a scan runs on the backend's own background thread, so the
 *  UI can show which layer is running right now instead of one long blind wait. Stops the moment
 *  the scan is no longer "running" (or `scanId` becomes null). */
export function useScanProgress(scanId: string | null): ScanPollState {
  const [state, setState] = useState<ScanPollState>({ status: null, layers: [], progress: [], error: null });
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

  useEffect(() => {
    setState({ status: scanId ? "running" : null, layers: [], progress: [], error: null });
    if (!scanId) return;
    let cancelled = false;

    async function poll() {
      try {
        const response = await fetch(`/api/scans/${scanId}`, { cache: "no-store" });
        const body = await response.json();
        if (cancelled) return;
        if (!response.ok) throw new Error(body.detail ?? `HTTP ${response.status}`);
        setState({ status: body.status, layers: body.layers ?? [], progress: body.progress ?? [], error: body.error ?? null });
        if (body.status === "running") timer.current = setTimeout(poll, POLL_MS);
      } catch (error) {
        if (!cancelled) {
          setState((s) => ({ ...s, status: "failed", error: error instanceof Error ? error.message : String(error) }));
        }
      }
    }
    poll();
    return () => {
      cancelled = true;
      clearTimeout(timer.current);
    };
  }, [scanId]);

  return state;
}

export interface AiScanPollState {
  status: "running" | "ok" | "failed" | null;
  total: number | null;
  done: number;
  error: string | null;
  summary: AiScanSummary | null;
}

/** Polls `GET /api/scans/{id}` while an AI scan judges call sites one at a time in the
 *  background, for a real "N of M judged" count instead of a blind spinner. Stops the moment
 *  it's no longer "running" (or `scanId` becomes null). */
export function useAiScanProgress(scanId: string | null): AiScanPollState {
  const [state, setState] = useState<AiScanPollState>({ status: null, total: null, done: 0, error: null, summary: null });
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

  useEffect(() => {
    setState({ status: scanId ? "running" : null, total: null, done: 0, error: null, summary: null });
    if (!scanId) return;
    let cancelled = false;

    async function poll() {
      try {
        const response = await fetch(`/api/scans/${scanId}`, { cache: "no-store" });
        const body = await response.json();
        if (cancelled) return;
        if (!response.ok) throw new Error(body.detail ?? `HTTP ${response.status}`);
        const status: "running" | "failed" | "ok" = body.ai_scan_status ?? "ok"; // null + no longer running means it finished
        setState({
          status,
          total: body.ai_scan_progress?.total ?? null,
          done: body.ai_scan_progress?.done ?? 0,
          error: body.ai_scan_error ?? null,
          summary: body.ai_scan ?? null,
        });
        if (status === "running") timer.current = setTimeout(poll, POLL_MS);
      } catch (error) {
        if (!cancelled) {
          setState((s) => ({ ...s, status: "failed", error: error instanceof Error ? error.message : String(error) }));
        }
      }
    }
    poll();
    return () => {
      cancelled = true;
      clearTimeout(timer.current);
    };
  }, [scanId]);

  return state;
}

/** A thin progress bar for a count of identical units of work (AI-scan call sites judged), as
 *  opposed to `ScanSteps`' named, ordered layers. */
export function AiScanProgressBar({ total, done }: { total: number | null; done: number }) {
  if (total === null) {
    return <div className="skeleton h-1.5 w-full rounded-full" />;
  }
  const pct = total > 0 ? Math.round((done / total) * 100) : 100;
  return (
    <div>
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-sunken">
        <div className="h-full rounded-full bg-brand transition-[width] duration-300" style={{ width: `${pct}%` }} />
      </div>
      <div className="mt-1 text-[11px] text-faint">{done} / {total} call site{total === 1 ? "" : "s"} judged</div>
    </div>
  );
}

/** A vertical checklist of a scan's layers: done (check + how long it took), running (spinner),
 *  not started yet (a hollow ring). `layers` is the scan's own ordered layer list, already known
 *  from the very first poll — the layers a scan will run never change mid-scan. */
export function ScanSteps({ layers, progress }: { layers: string[]; progress: ScanProgressItem[] }) {
  const done = new Map(progress.map((p) => [p.layer, p.seconds]));
  return (
    <ul className="space-y-1.5">
      {layers.map((layer, i) => {
        const seconds = done.get(layer);
        const isDone = seconds !== undefined;
        const isCurrent = !isDone && i === done.size;
        const source = SCAN_LAYER_TO_SOURCE[layer];
        const label = source ? layerInfo(source).label : layer;
        return (
          <li key={layer} className="flex items-center gap-2 text-xs">
            {isDone ? (
              <Icon name="check" className="h-3.5 w-3.5 shrink-0 text-emerald-500" />
            ) : isCurrent ? (
              <span className="h-3 w-3 shrink-0 animate-spin rounded-full border-2 border-brand border-t-transparent" />
            ) : (
              <span className="h-2 w-2 shrink-0 rounded-full border-2 border-line-strong" />
            )}
            <span className={isDone ? "text-ink" : isCurrent ? "font-medium text-ink" : "text-faint"}>{label}</span>
            {isDone && (
              <span className="ml-auto tabular-nums text-faint">
                {seconds < 1 ? `${Math.round(seconds * 1000)} ms` : `${seconds.toFixed(1)}s`}
              </span>
            )}
          </li>
        );
      })}
    </ul>
  );
}
