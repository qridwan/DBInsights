"use client";

import { useState } from "react";
import { Icon } from "@/components/ui/icons";
import { STATUS_STYLE } from "@/components/ui/Badge";
import type { FindingStatus } from "@/lib/api";

const OPTIONS: { value: FindingStatus; label: string }[] = [
  { value: "open", label: "Open" },
  { value: "in_progress", label: "In progress" },
  { value: "resolved", label: "Resolved" },
  { value: "wont_fix", label: "Won't fix" },
];

/** Triage state for this finding's fingerprint, shared by every scan of this project: any
 *  signed-in dev can move it between open/in-progress/resolved/won't-fix and leave a note for
 *  whoever looks at it next. Status and note save together, on "Save", to avoid half-typed notes
 *  being committed the moment someone clicks a different status pill. */
export function StatusPicker({
  scan,
  finding,
  status: initialStatus,
  note: initialNote,
  updatedAt,
  updatedByName,
}: {
  scan: string;
  finding: string;
  status: FindingStatus;
  note: string | null;
  updatedAt: string | null;
  updatedByName: string | null;
}) {
  const [status, setStatus] = useState(initialStatus);
  const [note, setNote] = useState(initialNote ?? "");
  const [saved, setSaved] = useState({ status: initialStatus, note: initialNote ?? "" });
  const [savedAt, setSavedAt] = useState(updatedAt);
  const [savedBy, setSavedBy] = useState(updatedByName);
  const [state, setState] = useState<"idle" | "saving" | "error">("idle");
  const [error, setError] = useState("");

  const dirty = status !== saved.status || note !== saved.note;

  async function save() {
    setState("saving");
    setError("");
    try {
      const response = await fetch(`/api/findings/${scan}/${finding}/status`, {
        method: "PATCH",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ status, note: note.trim() ? note : null }),
      });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail ?? `HTTP ${response.status}`);
      setSaved({ status, note });
      setSavedAt(body.updated_at ?? null);
      setSavedBy(null); // the viewer who just saved it is the new "updated by", but we don't know their display name here
      setState("idle");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setState("error");
    }
  }

  return (
    <div className="rounded-xl border border-line bg-surface p-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-sm font-semibold text-ink">
          <Icon name="activity" className="h-4 w-4 text-brand" /> Status
        </div>
        {savedAt && (
          <span className="text-[11px] text-faint">
            Updated {new Date(savedAt).toLocaleString()}
            {savedBy ? ` by ${savedBy}` : ""}
          </span>
        )}
      </div>

      <div className="mt-3 flex flex-wrap gap-1.5">
        {OPTIONS.map((o) => {
          const active = status === o.value;
          const style = STATUS_STYLE[o.value];
          return (
            <button
              key={o.value}
              type="button"
              onClick={() => setStatus(o.value)}
              className={`rounded-full px-3 py-1 text-xs font-medium ring-1 ring-inset ${active ? style.pill : "bg-transparent text-muted ring-line hover:bg-sunken"}`}
            >
              {o.label}
            </button>
          );
        })}
      </div>

      <textarea
        value={note}
        onChange={(e) => setNote(e.target.value)}
        placeholder="Add a note for whoever looks at this next..."
        rows={3}
        className="mt-3 w-full rounded-lg border border-line-strong bg-surface px-3 py-2 text-sm text-ink placeholder:text-faint focus:border-brand focus:outline-none focus:ring-2 focus:ring-brand/25"
      />

      {state === "error" && (
        <p role="alert" className="mt-2 text-xs text-red-600 dark:text-red-400">
          Could not save: {error}
        </p>
      )}

      <div className="mt-3 flex items-center justify-end gap-3">
        {dirty && <span className="mr-auto text-xs text-muted">Unsaved changes</span>}
        <button
          type="button"
          onClick={save}
          disabled={!dirty || state === "saving"}
          className="rounded-lg bg-brand px-3.5 py-1.5 text-sm font-medium text-brand-ink hover:opacity-90 disabled:opacity-50"
        >
          {state === "saving" ? "Saving..." : "Save"}
        </button>
      </div>
    </div>
  );
}
