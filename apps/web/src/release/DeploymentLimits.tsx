/** Limits for each end user of a deployment (AIQ-09): calls a minute, runs a day and USD a day, for each person who
 * calls its API (by the `user_id` they pass or their OAuth sign-in) and each visitor of its share link. The
 * deployment's own rate limit still holds for everyone together. Builders only. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { apiFetch } from "../api/client";
import type { DeploymentOut, EndUserLimits } from "../api/generated";

type Field = keyof EndUserLimits;
const FIELDS: { key: Field; label: string; step: string }[] = [
  { key: "requests_per_minute", label: "Calls a minute", step: "1" },
  { key: "runs_per_day", label: "Runs a day", step: "1" },
  { key: "usd_per_day", label: "USD a day", step: "0.01" },
];

/** A form value as the API wants it: empty is no limit. */
export function limitOf(text: string): number | null {
  const n = Number(text);
  return text.trim() === "" || !Number.isFinite(n) || n <= 0 ? null : n;
}

export function DeploymentLimits({ deployment }: { deployment: DeploymentOut }) {
  const qc = useQueryClient();
  const queryKey = ["deployment-limits", deployment.id];
  const limits = useQuery({ queryKey, queryFn: () => apiFetch<EndUserLimits>(`/deployments/${deployment.id}/limits`) });
  const [form, setForm] = useState<Record<Field, string>>({ requests_per_minute: "", runs_per_day: "", usd_per_day: "" });
  const [note, setNote] = useState<string | null>(null);
  useEffect(() => {
    if (!limits.data) return;
    const d = limits.data;
    setForm({
      requests_per_minute: d.requests_per_minute?.toString() ?? "", runs_per_day: d.runs_per_day?.toString() ?? "",
      usd_per_day: d.usd_per_day?.toString() ?? "",
    });
  }, [limits.data]);
  const save = useMutation({
    mutationFn: () => apiFetch<EndUserLimits>(`/deployments/${deployment.id}/limits`, {
      method: "PUT",
      json: Object.fromEntries(FIELDS.map((f) => [f.key, limitOf(form[f.key])])),
    }),
    onSuccess: (out) => { qc.setQueryData(queryKey, out); setNote("Saved."); },
  });
  const set = Object.values(limits.data ?? {}).some((v) => v != null);
  const error = (limits.error ?? save.error) as Error | null;
  return (
    <details className="connect small" data-testid={`limits-${deployment.environment}`}>
      <summary>Limits for each end user{set ? ": on" : ""}</summary>
      <p>
        Keep one person from using up this deployment for everyone else. Each person calling its API (by the{" "}
        <code>user_id</code> the caller passes, or their OAuth sign-in) and each visitor of its share link gets these
        limits; a call over one is refused (429) before its run starts. Empty: no limit. Calls that name no end user
        count only against the deployment&apos;s own rate limit.
      </p>
      {error && <p className="error-text" role="alert">{error.message}</p>}
      {limits.data && (
        <form className="row gap" onSubmit={(e) => { e.preventDefault(); setNote(null); save.mutate(); }}>
          {FIELDS.map((f) => (
            <label key={f.key}>{f.label}
              <input type="number" min="0" step={f.step} value={form[f.key]} aria-label={f.label} placeholder="no limit"
                onChange={(e) => setForm((s) => ({ ...s, [f.key]: e.target.value }))} />
            </label>
          ))}
          <button type="submit" disabled={save.isPending}>Save limits</button>
        </form>
      )}
      {note && <p className="muted" role="status">{note}</p>}
    </details>
  );
}
