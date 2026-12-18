"use client";

import Link from "next/link";
import { useEffect, useSyncExternalStore } from "react";
import { AiScanProgressBar, ScanSteps, useAiScanProgress, useScanProgress } from "@/components/ScanSteps";

export type ActiveScan =
  | { running: false }
  | { running: true; mine: false }
  | { running: true; mine: true; scan_id: string; app: string; kind: "scan" | "ai" };

/** Poll interval while a scan is running. When idle there is no polling at all. */
const RUNNING_POLL_MS = 2000;

/* One shared checker for the whole page, however many components use it: every button used to
 * run its own 2-second loop, even with nothing running. Now the API is asked once when the
 * first user mounts, again when the tab regains focus or becomes visible, and on demand
 * (refreshActiveScan, e.g. after a 409) — and polled only while a scan is actually running. */
let current: ActiveScan | null = null;
let subscribers = 0;
let timer: ReturnType<typeof setTimeout> | undefined;
let inFlight = false;
const listeners = new Set<() => void>();

function publish(next: ActiveScan) {
  if (JSON.stringify(next) === JSON.stringify(current)) return;
  current = next;
  listeners.forEach((l) => l());
}

export async function refreshActiveScan(): Promise<void> {
  if (inFlight) return;
  inFlight = true;
  clearTimeout(timer);
  try {
    const response = await fetch("/api/scans/active", { cache: "no-store" });
    if (response.ok) publish((await response.json()) as ActiveScan);
  } catch {
    // API unreachable: keep the last answer; the regular error paths report it.
  } finally {
    inFlight = false;
  }
  if (subscribers > 0 && current?.running) timer = setTimeout(refreshActiveScan, RUNNING_POLL_MS);
}

function onWake() {
  if (document.visibilityState === "visible") void refreshActiveScan();
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** Whether a scan is running behind the scene (another tab, page or user). Only one scan runs
 * at a time, so the UI shows it instead of letting a click fail with "a scan is already
 * running". `null` until the first answer, or while `enabled` is false. */
export function useActiveScan(enabled = true): ActiveScan | null {
  const value = useSyncExternalStore(subscribe, () => current, () => null);

  useEffect(() => {
    if (!enabled) return;
    subscribers += 1;
    if (subscribers === 1) {
      window.addEventListener("focus", onWake);
      document.addEventListener("visibilitychange", onWake);
      void refreshActiveScan();
    }
    return () => {
      subscribers -= 1;
      if (subscribers === 0) {
        clearTimeout(timer);
        window.removeEventListener("focus", onWake);
        document.removeEventListener("visibilitychange", onWake);
      }
    };
  }, [enabled]);

  return enabled ? value : null;
}

function Spinner() {
  return <span className="h-3 w-3 shrink-0 animate-spin rounded-full border-2 border-brand border-t-transparent" />;
}

/** "Already scanning" panel, with live progress when the running scan is the viewer's own. */
export function ActiveScanNotice({ active, compact = false }: { active: ActiveScan; compact?: boolean }) {
  const own = active.running && active.mine ? active : null;
  const scanProgress = useScanProgress(own?.kind === "scan" ? own.scan_id : null);
  const aiProgress = useAiScanProgress(own?.kind === "ai" ? own.scan_id : null);
  if (!active.running) return null;

  const title = own
    ? `${own.kind === "ai" ? "AI scan" : "Scan"} of ${own.app} is running`
    : "Another scan is running";

  return (
    <div className={`rounded-lg border border-line bg-sunken text-xs ${compact ? "w-64 p-2.5" : "p-3"}`} role="status">
      <div className="flex items-center gap-2 font-semibold text-ink">
        <Spinner /> {title}
        {own && (
          <Link href={`/${own.app}?scan=${own.scan_id}`} className="ml-auto font-medium text-brand hover:underline">
            View
          </Link>
        )}
      </div>
      {own?.kind === "scan" && scanProgress.layers.length > 0 && (
        <div className="mt-2">
          <ScanSteps layers={scanProgress.layers} progress={scanProgress.progress} />
        </div>
      )}
      {own?.kind === "ai" && (
        <div className="mt-2">
          <AiScanProgressBar total={aiProgress.total} done={aiProgress.done} />
        </div>
      )}
      <p className="mt-1.5 text-muted">
        Only one scan runs at a time. You can start a new one as soon as this finishes.
      </p>
    </div>
  );
}
