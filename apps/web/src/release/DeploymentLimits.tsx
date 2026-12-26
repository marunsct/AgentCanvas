/** Limits for each end user of a deployment (AIQ-09): calls a minute, runs a day and USD a day, for each person who
 * calls its API (by the `user_id` they pass or their OAuth sign-in) and each visitor of its share link. The
 * deployment's own rate limit still holds for everyone together. Builders only. Also its runs at once, for everyone
 * together (OPS-4): more wait in the run queue. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { apiFetch } from "../api/client";
import type { DeploymentOut, EndUserLimits, RunLimit } from "../api/generated";
import { msg, rich, useT } from "../i18n";

type Field = keyof EndUserLimits;
const FIELDS: { key: Field; label: string; step: string }[] = [
  { key: "requests_per_minute", label: msg("limits.callsPerMinute"), step: "1" },
  { key: "runs_per_day", label: msg("limits.runsPerDay"), step: "1" },
  { key: "usd_per_day", label: msg("limits.usdPerDay"), step: "0.01" },
];

/** A form value as the API wants it: empty is no limit (the form refuses 0, which would not mean "none"). */
export function limitOf(text: string): number | null {
  const n = Number(text);
  return text.trim() === "" || !Number.isFinite(n) || n <= 0 ? null : n;
}

export function DeploymentLimits({ deployment }: { deployment: DeploymentOut }) {
  const t = useT();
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
    onSuccess: ({ out, run }) => { qc.setQueryData(queryKey, out); qc.setQueryData(runKey, run); setNote(t("limits.saved")); },
  });
  const set = Object.values(limits.data ?? {}).some((v) => v != null) || runLimit.data?.max_concurrent_runs != null;
  const error = (limits.error ?? runLimit.error ?? save.error) as Error | null;
  return (
    <details className="connect small" data-testid={`limits-${deployment.environment}`}>
      <summary>{set ? t("limits.titleOn") : t("limits.title")}</summary>
      <p>
        {rich("limits.intro", { field: <code className="inline">user_id</code> /* i18n-ignore: an API field */ })}
      </p>
      {error && <p className="error-text" role="alert">{error.message}</p>}
      {limits.data && (
        <form className="row gap" onSubmit={(e) => { e.preventDefault(); setNote(null); save.mutate(); }}>
          {FIELDS.map((f) => (
            <label key={f.key}>{t(f.label)}
              <input type="number" min={f.step} step={f.step} value={form[f.key]} aria-label={t(f.label)} placeholder={t("limits.none")}
                onChange={(e) => setForm((s) => ({ ...s, [f.key]: e.target.value }))} />
            </label>
          ))}
          <label title={t("limits.atOnceHint")}>{t("limits.atOnce")}
            <input type="number" min="1" step="1" value={atOnce} aria-label={t("limits.atOnce")} placeholder={t("limits.none")}
              onChange={(e) => setAtOnce(e.target.value)} />
          </label>
          <button type="submit" disabled={save.isPending}>{t("limits.save")}</button>
        </form>
      )}
      {note && <p className="muted" role="status">{note}</p>}
    </details>
  );
}
