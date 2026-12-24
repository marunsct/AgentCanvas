/** Limits for each end user of a deployment (AIQ-09): calls a minute, runs a day and USD a day, for each person who
 * calls its API (by the `user_id` they pass or their OAuth sign-in) and each visitor of its share link. The
 * deployment's own rate limit still holds for everyone together. Builders only. Also its runs at once, for everyone
 * together (OPS-4): more wait in the run queue. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { apiFetch } from "../api/client";
import type { DeploymentOut, EndUserLimits, RunLimit } from "../api/generated";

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
  const runKey = ["deployment-run-limit", deployment.id];
  const runLimit = useQuery({ queryKey: runKey, queryFn: () => apiFetch<RunLimit>(`/deployments/${deployment.id}/run-limit`) });
  const [form, setForm] = useState<Record<Field, string>>({ requests_per_minute: "", runs_per_day: "", usd_per_day: "" });
  const [atOnce, setAtOnce] = useState("");
  useEffect(() => { if (runLimit.data) setAtOnce(runLimit.data.max_concurrent_runs?.toString() ?? ""); }, [runLimit.data]);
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
    mutationFn: async () => {
      const out = await apiFetch<EndUserLimits>(`/deployments/${deployment.id}/limits`, {
        method: "PUT",
        json: Object.fromEntries(FIELDS.map((f) => [f.key, limitOf(form[f.key])])),
      });
      const n = limitOf(atOnce);
      const run = await apiFetch<RunLimit>(`/deployments/${deployment.id}/run-limit`, {
        method: "PUT", json: { max_concurrent_runs: n === null ? null : Math.floor(n) },
      });
      return { out, run };
    },
    onSuccess: ({ out, run }) => { qc.setQueryData(queryKey, out); qc.setQueryData(runKey, run); setNote("Saved."); },
  });
  const set = Object.values(limits.data ?? {}).some((v) => v != null) || runLimit.data?.max_concurrent_runs != null;
  const error = (limits.error ?? runLimit.error ?? save.error) as Error | null;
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
          <label title="The most of its runs that go at once, for everyone together; more wait in the run queue">Runs at once
            <input type="number" min="0" step="1" value={atOnce} aria-label="Runs at once" placeholder="no limit"
              onChange={(e) => setAtOnce(e.target.value)} />
          </label>
          <button type="submit" disabled={save.isPending}>Save limits</button>
        </form>
      )}
      {note && <p className="muted" role="status">{note}</p>}
    </details>
  );
}
