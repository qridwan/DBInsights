"use client";

import { useEffect, useState } from "react";
import { Icon } from "@/components/ui/icons";
import { Markdown } from "@/components/ui/Markdown";

interface Result { issue: string; root_cause: string; impact: string; recommendation: string }

/** Downstream text only. It cannot change the severity or confidence shown next to it.
 *
 * An explanation, once generated for a finding, is saved — the next person (or the same person,
 * reloading the page) sees it immediately, not behind another click: on mount this checks for an
 * already-saved one for free (no model call), and only shows "Explain this finding" if there
 * truly isn't one yet. */
export function Explanation({ scan, finding }: { scan: string; finding: string }) {
  const [state, setState] = useState<"checking" | "idle" | "loading" | "done" | "error">("checking");
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let cancelled = false;
    setState("checking");
    fetch(`/api/explain/${scan}/${finding}/cached`)
      .then(async (response) => {
        if (cancelled) return;
        if (response.status === 404) {
          setState("idle");
          return;
        }
        const body = await response.json();
        if (!response.ok) throw new Error(body.detail ?? `HTTP ${response.status}`);
        setResult(body);
        setState("done");
      })
      .catch(() => {
        if (!cancelled) setState("idle"); // a failed check just falls back to the manual button
      });
    return () => {
      cancelled = true;
    };
  }, [scan, finding]);

  async function load() {
    setState("loading");
    try {
      const response = await fetch(`/api/explain/${scan}/${finding}`);
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail ?? `HTTP ${response.status}`);
      setResult(body);
      setState("done");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setState("error");
    }
  }

  return (
    <div className="rounded-xl border border-line bg-gradient-to-br from-brand-soft to-surface p-5">
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-center gap-2 text-sm font-semibold text-ink"><Icon name="spark" className="h-4 w-4 text-brand" /> AI explanation</div>
        <span className="text-right text-[11px] text-muted">Written from the evidence only. It cannot change severity or confidence.</span>
      </div>
      {state === "idle" && (
        <button onClick={load} className="mt-3 rounded-lg bg-brand px-3.5 py-2 text-sm font-medium text-brand-ink hover:opacity-90">Explain this finding</button>
      )}
      {(state === "loading" || state === "checking") && <div className="mt-3 space-y-2"><div className="skeleton h-3.5 w-full" /><div className="skeleton h-3.5 w-11/12" /><div className="skeleton h-3.5 w-3/5" /></div>}
      {state === "error" && (
        <p className="mt-3 rounded-lg bg-surface p-3 text-sm text-muted ring-1 ring-line">Not available right now: {error}</p>
      )}
      {state === "done" && result && (
        <div className="mt-3 space-y-4 text-sm leading-relaxed text-ink">
          <div className="text-base font-medium"><Markdown text={result.issue} /></div>
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="rounded-lg bg-surface p-3 ring-1 ring-line">
              <div className="mb-1 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-muted"><Icon name="code" className="h-3.5 w-3.5" /> Root cause</div>
              <div className="text-ink"><Markdown text={result.root_cause} /></div>
            </div>
            <div className="rounded-lg bg-surface p-3 ring-1 ring-line">
              <div className="mb-1 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-muted"><Icon name="alert" className="h-3.5 w-3.5" /> Impact</div>
              <div className="text-ink"><Markdown text={result.impact} /></div>
            </div>
          </div>
          <div className="rounded-lg bg-brand-soft p-3 ring-1 ring-brand/25">
            <div className="mb-1 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-brand"><Icon name="check" className="h-3.5 w-3.5" /> Recommendation</div>
            <div className="text-ink"><Markdown text={result.recommendation} /></div>
          </div>
        </div>
      )}
    </div>
  );
}
