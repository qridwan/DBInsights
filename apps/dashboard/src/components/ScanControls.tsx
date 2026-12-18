"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { ActiveScanNotice, refreshActiveScan, useActiveScan } from "@/components/ActiveScan";
import { Icon } from "@/components/ui/icons";
import { AiScanProgressBar, ScanSteps, useAiScanProgress, useScanProgress } from "@/components/ScanSteps";

export function RunScan({ app, project = false }: { app: string; project?: boolean }) {
  const router = useRouter();
  const [state, setState] = useState<"idle" | "launching" | "running" | "error">("idle");
  const [message, setMessage] = useState("");
  const [scanId, setScanId] = useState<string | null>(null);
  const progress = useScanProgress(state === "running" ? scanId : null);
  const active = useActiveScan(state === "idle" || state === "error");

  // A scan of yours that ran behind the scene just finished: reload so its results show.
  const wasRunningMine = useRef(false);
  useEffect(() => {
    const mine = Boolean(active?.running && active.mine);
    if (wasRunningMine.current && !active?.running) router.refresh();
    wasRunningMine.current = mine;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active]);

  useEffect(() => {
    if (state !== "running" || !scanId) return;
    if (progress.status === "ok") {
      setState("idle");
      router.push(`/${app}?scan=${scanId}`);
      router.refresh();
    } else if (progress.status === "failed") {
      setState("error");
      setMessage(progress.error ?? "the scan failed");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [progress.status]);

  async function run() {
    setState("launching");
    setMessage("");
    try {
      const response = await fetch(project ? `/api/project/${app}` : `/api/scan/${app}`, { method: "POST" });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail ?? "scan failed");
      setScanId(body.scan_id);
      setState("running");
    } catch (error) {
      setState("error");
      setMessage(error instanceof Error ? error.message : String(error));
      void refreshActiveScan(); // a 409 means a scan started elsewhere: show it now
    }
  }

  if (state === "launching" || state === "running") {
    return (
      <div className="w-64 rounded-xl border border-line bg-surface p-3.5 shadow-card">
        <div className="mb-2 flex items-center gap-2 text-xs font-semibold text-ink">
          <span className="h-3 w-3 animate-spin rounded-full border-2 border-brand border-t-transparent" /> Scanning...
        </div>
        {progress.layers.length > 0 ? (
          <ScanSteps layers={progress.layers} progress={progress.progress} />
        ) : (
          <div className="space-y-2">
            <div className="skeleton h-3 w-full" />
            <div className="skeleton h-3 w-4/5" />
          </div>
        )}
      </div>
    );
  }

  if (active?.running) return <ActiveScanNotice active={active} compact />;

  return (
    <div className="flex items-center gap-3">
      {state === "error" && <span role="alert" className="max-w-xs truncate text-xs text-red-600 dark:text-red-400" title={message}>{message}</span>}
      <button onClick={run} className="inline-flex items-center gap-2 rounded-lg bg-brand px-3.5 py-2 text-sm font-medium text-brand-ink shadow-card hover:opacity-90">
        <Icon name="refresh" />
        {project ? "Scan again" : "Run scan"}
      </button>
    </div>
  );
}

interface AiProvider {
  name: string;
  label: string;
  model: string;
  free: boolean;
  local: boolean;
}

function providerOptionLabel(p: AiProvider): string {
  const tag = p.local ? "local, free" : p.free ? "free" : "paid";
  return `${p.label}: ${p.model} (${tag})`;
}

/** Only providers with a key configured (or a reachable local server) come back from the API. */
function useAiProviders(enabled: boolean) {
  const [providers, setProviders] = useState<AiProvider[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;
    fetch("/api/ai-providers")
      .then(async (response) => {
        const body = await response.json();
        if (!response.ok) throw new Error(body.detail ?? "could not load AI providers");
        if (!cancelled) setProviders(body as AiProvider[]);
      })
      .catch((e) => {
        if (!cancelled) {
          setProviders([]);
          setError(e instanceof Error ? e.message : String(e));
        }
      });
    return () => {
      cancelled = true;
    };
  }, [enabled]);
  return { providers, error };
}

/** Admin-only, opt-in, and never automatic: Approach D (services/analyzers/llm) costs a real API
 * call per discovered window. A click here is a deliberate decision to spend money, not a side
 * effect of viewing a scan — the confirm step says so before anything runs. */
export function RunAiScan({ scanId }: { scanId: string }) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [provider, setProvider] = useState("");
  const { providers, error: providersError } = useAiProviders(open);

  useEffect(() => {
    if (providers && providers.length > 0 && !providers.some((p) => p.name === provider)) {
      setProvider(providers[0].name);
    }
  }, [providers, provider]);
  const [state, setState] = useState<"idle" | "launching" | "running" | "error" | "done">("idle");
  const [message, setMessage] = useState("");
  const [activeScanId, setActiveScanId] = useState<string | null>(null);
  const progress = useAiScanProgress(state === "running" ? activeScanId : null);

  useEffect(() => {
    if (state !== "running" || !activeScanId) return;
    if (progress.status === "ok") {
      setState("done");
      const summary = progress.summary;
      setMessage(
        summary
          ? `${summary.findingsAdded} finding${summary.findingsAdded === 1 ? "" : "s"} added from ${summary.windowsScanned} window${summary.windowsScanned === 1 ? "" : "s"} (${summary.usage.calls} model calls).`
          : "Done.",
      );
      router.refresh();
    } else if (progress.status === "failed") {
      setState("error");
      setMessage(progress.error ?? "AI scan failed");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [progress.status]);

  async function run() {
    setState("launching");
    setMessage("");
    try {
      const response = await fetch(`/api/ai-scan/${scanId}`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ provider }),
      });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail ?? "AI scan failed");
      setActiveScanId(scanId);
      setState("running");
    } catch (error) {
      setState("error");
      setMessage(error instanceof Error ? error.message : String(error));
      void refreshActiveScan(); // a 409 means a scan started elsewhere: show it now
    }
  }

  const busy = state === "launching" || state === "running";
  // Another scan is running (the notice next to "Run scan" shows which): wait for it.
  const active = useActiveScan(!busy);
  const blocked = !busy && Boolean(active?.running);

  if (!open) {
    return (
      <button onClick={() => setOpen(true)} disabled={blocked} title={blocked ? "A scan is already running" : undefined} className="inline-flex items-center gap-2 rounded-lg border border-line bg-surface px-3.5 py-2 text-sm font-medium text-ink shadow-card hover:border-line-strong disabled:opacity-60">
        <Icon name="spark" />
        Run AI scan
      </button>
    );
  }


  return (
    <div className="flex flex-col gap-2 rounded-lg border border-line bg-surface p-3 text-sm shadow-card">
      <p className="max-w-xs text-xs text-muted">
        Asks a language model to judge each candidate call site. This costs real API calls and
        takes longer than the regular scan, and — unlike the static rules — its output is not
        guaranteed to be identical next time you run it.
      </p>
      {busy && (
        <div className="w-56">
          <AiScanProgressBar total={progress.total} done={progress.done} />
        </div>
      )}
      <div className="flex items-center gap-2">
        <select value={provider} onChange={(e) => setProvider(e.target.value)} disabled={busy || !providers?.length} className="max-w-[16rem] rounded-md border border-line bg-canvas px-2 py-1 text-xs">
          {providers === null && <option value="">Loading models...</option>}
          {providers?.length === 0 && <option value="">No model available</option>}
          {providers?.map((p) => <option key={p.name} value={p.name}>{providerOptionLabel(p)}</option>)}
        </select>
        <button onClick={run} disabled={busy || blocked || !provider} className="inline-flex items-center gap-1.5 rounded-md bg-brand px-2.5 py-1.5 text-xs font-medium text-brand-ink hover:opacity-90 disabled:opacity-70">
          {busy && <span className="h-3 w-3 animate-spin rounded-full border-2 border-current border-t-transparent" />}
          {busy ? "Scanning..." : "Confirm and run"}
        </button>
        <button onClick={() => setOpen(false)} disabled={busy} className="text-xs text-muted hover:underline">Cancel</button>
      </div>
      {providers?.length === 0 && (
        <p className="max-w-xs text-xs text-muted">
          {providersError ||
            "No model is configured. Add a key (ANTHROPIC_API_KEY, DEEPSEEK_API_KEY, GROQ_API_KEY, GEMINI_API_KEY, OPENROUTER_API_KEY or OPENAI_API_KEY) to .env, or start Ollama locally, then restart the API."}
        </p>
      )}
      {state === "error" && <p role="alert" className="text-xs text-red-600 dark:text-red-400">{message}</p>}
      {state === "done" && <p className="text-xs text-emerald-700 dark:text-emerald-400">{message}</p>}
    </div>
  );
}
