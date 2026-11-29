"use client";

import { useEffect, useRef, useState } from "react";
import { Icon } from "@/components/ui/icons";
import { layerInfo, SCAN_LAYER_TO_SOURCE } from "@/lib/ui";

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
