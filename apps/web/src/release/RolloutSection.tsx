/** Staged rollouts of one deployment (AIQ-03), in the Publish drawer: try another version on part of the traffic
 * first. A canary sends a share of new conversations to it, step by step; a shadow rollout runs a share of live runs
 * again on it as hidden dry runs. While one runs: how the candidate compares with the live version, move it on or
 * complete it, stop it. Below: the deployment's rollouts before. Where the environment's rule asks for approvals, a
 * rollout waits for its release request (decided in the Inbox). */
import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { ApiError, apiFetch } from "../api/client";
import type { ArmStats, Check, DeploymentOut, RolloutIn, RolloutOut, RolloutPage, VersionOut } from "../api/generated";
import { can } from "../api/session";
import { useT } from "../i18n";
import { confirmDialog, promptDialog, toast } from "../ui/dialog";
import { ago, exact } from "../ui/time";
import { CheckList } from "./ApprovalSection";
import { DEFAULT_RULES, describe, parseSteps, pct, rulesOf, rulesText, type RulesForm } from "./rollout";

export const ROLLING = ["pending", "active"];
const POLL_MS = 15_000; // the controller compares every 30 s
const STATUS: Record<string, string> = {
  pending: "waiting for approval", active: "running", completed: "completed", aborted: "stopped",
  rolled_back: "rolled back", cancelled: "cancelled",
};

async function latest(depId: string): Promise<RolloutOut | null> {
  try {
    return await apiFetch<RolloutOut>(`/deployments/${depId}/rollout`);
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) return null; // it has had none
    throw e;
  }
}

export function RolloutSection({ deployment, wfId }: { deployment: DeploymentOut; wfId: string }) {
  const qc = useQueryClient();
  const key = ["rollout", deployment.id];
  const current = useQuery({
    queryKey: key, queryFn: () => latest(deployment.id),
    refetchInterval: (q) => (q.state.data && ROLLING.includes(q.state.data.status) ? POLL_MS : false),
  });
  const history = useInfiniteQuery({
    queryKey: ["rollouts", deployment.id],
    queryFn: ({ pageParam }) => apiFetch<RolloutPage>(`/deployments/${deployment.id}/rollouts?limit=10${pageParam ? `&cursor=${encodeURIComponent(pageParam)}` : ""}`),
    initialPageParam: "",
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: key });
    void qc.invalidateQueries({ queryKey: ["rollouts", deployment.id] });
    void qc.invalidateQueries({ queryKey: ["deployments", wfId] });
    void qc.invalidateQueries({ queryKey: ["release-requests"] });
  };
  const ro = current.data ?? null;
  const rolling = ro !== null && ROLLING.includes(ro.status);
  const past = (history.data?.pages ?? []).flatMap((p) => p.items).filter((r) => !ROLLING.includes(r.status));
  return (
    <details className="connect small" data-testid={`rollout-${deployment.environment}`} open={rolling || undefined}>
      <summary>Staged rollout{ro && rolling ? `: ${STATUS[ro.status]}` : ""}</summary>
      <p>
        Try another version on part of {deployment.environment}&apos;s traffic before it serves everyone; v{deployment.semver} keeps
        serving the rest. A <b>canary</b> sends a share of new conversations to it, step by step; a <b>shadow</b> rollout runs a
        share of live runs again on it as dry runs nobody sees. A candidate that does worse than live is rolled back on its own.
      </p>
      {current.error && <p className="error-text" role="alert">{(current.error as Error).message}</p>}
      {current.isPending ? <p className="muted" role="status">Loading…</p>
        : ro && rolling ? <Current ro={ro} onChange={refresh} />
          : can("builder") && <StartForm deployment={deployment} wfId={wfId} onStarted={refresh} />}
      {past.length > 0 && (
        <>
          <h5>Before</h5>
          <ul className="version-list" data-testid="rollout-history">
            {past.map((r) => (
              <li key={r.id}>
                <span className={`badge${r.status === "completed" ? " ok" : r.status === "rolled_back" ? " warn" : ""}`}>{STATUS[r.status] ?? r.status}</span>{" "}
                {r.mode} of v{r.candidate_semver} (against v{r.live_semver ?? "?"}){" "}
                <small className="muted" title={exact(r.ended_at ?? r.created_at)}>{ago(r.ended_at ?? r.created_at)}</small>
                {r.reason && <div className="muted">{r.reason}</div>}
              </li>
            ))}
          </ul>
          {history.hasNextPage && (
            <button type="button" className="link small" disabled={history.isFetchingNextPage} onClick={() => void history.fetchNextPage()}>
              Older rollouts
            </button>
          )}
        </>
      )}
    </details>
  );
}

function Stats({ live, candidate, liveSemver, candidateSemver }: { live: ArmStats; candidate: ArmStats; liveSemver: string; candidateSemver: string }) {
  const t = useT();
  const between = (i?: number[] | null) => (i ? ` · ${t("rollout.interval", { low: pct(i[0]), high: pct(i[1]) })}` : "");
  const rows: [string, (a: ArmStats) => string][] = [
    ["Finished runs", (a) => String(a.runs)],
    ["Error rate", (a) => `${pct(a.error_rate)} (${a.errors})${between(a.error_interval)}`],
    ["Stopped by a guard", (a) => `${pct(a.guard_block_rate)} (${a.guard_blocked})${between(a.guard_block_interval)}`],
    ["Mean online score", (a) => (a.mean_score == null ? "–" : `${a.mean_score.toFixed(2)} (${a.scored} scores)`)],
    [t("rollout.cost"), (a) => (a.mean_cost_usd == null ? "–" : `$${a.mean_cost_usd.toFixed(4)}`)],
    [t("rollout.time"), (a) => (a.mean_seconds == null ? "–" : `${a.mean_seconds.toFixed(1)} s`)],
  ];
  return (
    <table className="table" data-testid="rollout-stats">
      <thead><tr><th /><th>Live v{liveSemver}</th><th>Candidate v{candidateSemver}</th></tr></thead>
      <tbody>{rows.map(([label, f]) => <tr key={label}><th scope="row">{label}</th><td>{f(live)}</td><td>{f(candidate)}</td></tr>)}</tbody>
    </table>
  );
}

function Current({ ro, onChange }: { ro: RolloutOut; onChange: () => void }) {
  const t = useT();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const last = ro.mode === "shadow" || ro.step + 1 >= ro.steps.length;
  const post = async (what: "advance" | "abort", json: object) => {
    setBusy(true);
    setError(null);
    try {
      const out = await apiFetch<RolloutOut>(`/deployments/${ro.deployment_id}/rollout/${what}`, { method: "POST", json });
      toast(what === "abort" ? "Rollout stopped" : out.status === "completed" ? `v${out.candidate_semver} is live in ${out.environment}` : `Now ${out.percent} % of new conversations`);
      onChange();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const advance = async () => {
    if (last && !(await confirmDialog({
      title: `Release v${ro.candidate_semver} to ${ro.environment}?`,
      body: "The rollout completes: the candidate serves everyone, as a promotion in the release history (the quick checks run once more).",
      confirm: "Complete and release",
    }))) return;
    await post("advance", {});
  };
  const abort = async () => {
    const reason = await promptDialog({
      title: ro.status === "pending" ? "Withdraw this rollout?" : "Stop this rollout?",
      body: ro.status === "pending"
        ? "Its release request is withdrawn with it."
        : `New conversations get v${ro.live_semver ?? "the live version"} again; conversations that began on the candidate continue on it when they can.`,
      confirm: ro.status === "pending" ? "Withdraw" : "Stop rollout", danger: true,
      input: { label: "Why (kept with the rollout and in the audit log)", value: "" },
    });
    if (reason === null) return;
    await post("abort", { reason: reason.trim() });
  };
  const cmp = ro.comparison;
  return (
    <div data-testid="rollout-current">
      <p>
        <span className={`badge${ro.status === "pending" ? " warn" : ""}`}>{STATUS[ro.status]}</span>{" "}
        <b>{describe(ro)}</b>
        {ro.started_at && <> · started <span title={exact(ro.started_at)}>{ago(ro.started_at)}</span></>}
      </p>
      {ro.message && <p className="muted">{ro.message}</p>}
      {ro.status === "pending" && (
        <p className="callout small" data-testid="rollout-pending">
          It starts once its release request is approved{ro.release_request_id && <> (<Link to={`/inbox?release=${ro.release_request_id}`}>see it in the Inbox</Link>)</>}.
        </p>
      )}
      {cmp && (
        <>
          <Stats live={cmp.live} candidate={cmp.candidate} liveSemver={ro.live_semver ?? "?"} candidateSemver={ro.candidate_semver} />
          {cmp.breach ? <p className="error-text" role="alert" data-testid="rollout-breach">Breaks a rule: {cmp.breach}. It is rolled back at the next check.</p>
            : cmp.waiting_for ? <p className="muted" data-testid="rollout-waiting">{cmp.judged ? t("rollout.waitingScores", { what: cmp.waiting_for }) : t("rollout.tooEarly", { what: cmp.waiting_for })}</p>
              : <p className="muted">Healthy so far.</p>}
        </>
      )}
      <p className="muted">{rulesText(ro.rules, ro.mode)}</p>
      {can("builder") && (
        <div className="row gap">
          <button type="button" className="primary small" disabled={busy || ro.status !== "active"} onClick={() => void advance()}>
            {last ? `Complete: release v${ro.candidate_semver}` : `Move to ${ro.steps[ro.step + 1]} %`}
          </button>
          <button type="button" className="small danger" disabled={busy} onClick={() => void abort()}>
            {ro.status === "pending" ? "Withdraw" : "Stop rollout"}
          </button>
        </div>
      )}
      {error && <p className="error-text" role="alert">{error}</p>}
    </div>
  );
}

function StartForm({ deployment, wfId, onStarted }: { deployment: DeploymentOut; wfId: string; onStarted: () => void }) {
  const t = useT();
  const versions = useQuery({ queryKey: ["versions", wfId], queryFn: () => apiFetch<VersionOut[]>(`/workflows/${wfId}/versions`) });
  const others = (versions.data ?? []).filter((v) => v.id !== deployment.version_id);
  const [version, setVersion] = useState("");
  const [mode, setMode] = useState<"canary" | "shadow">("canary");
  const [steps, setSteps] = useState("5, 25, 50, 100");
  const [share, setShare] = useState("100");
  const [rules, setRules] = useState<RulesForm>(DEFAULT_RULES);
  const [message, setMessage] = useState("");
  const [checks, setChecks] = useState<Check[] | null>(null);
  const [invalid, setInvalid] = useState<string | null>(null);
  const picked = version || others[0]?.id || "";
  const start = useMutation({
    mutationFn: (override_reason?: string) => {
      const body: RolloutIn = { version: picked, mode, rules: rulesOf(rules), message: message.trim(), override_reason };
      if (mode === "canary") body.steps = parseSteps(steps) as RolloutIn["steps"];
      else body.percent = Math.min(100, Math.max(1, Math.floor(Number(share) || 100)));
      return apiFetch<RolloutOut>(`/deployments/${deployment.id}/rollout`, { method: "POST", json: body });
    },
    onSuccess: (out) => {
      setChecks(null);
      toast(out.status === "pending" ? "The rollout waits for approval: approvers see it in their Inbox" : `Rollout started: ${out.percent} %`);
      onStarted();
    },
    onError: (e) => setChecks(e instanceof ApiError ? (e.problem.checklist as Check[] | undefined) ?? null : null),
  });
  const submit = (override?: string) => {
    setInvalid(null);
    if (mode === "canary") {
      const parsed = parseSteps(steps);
      if (typeof parsed === "string") { setInvalid(parsed); return; }
    }
    start.mutate(override);
  };
  if (versions.isPending) return <p className="muted" role="status">Loading versions…</p>;
  if (!others.length) return <p className="muted" data-testid="rollout-no-version">Save another version first: a rollout tries a version that is not live here yet.</p>;
  const rule = (k: keyof RulesForm, label: string, title: string, step = "1") => (
    <label title={title}>{label}
      <input type="number" min="0" step={step} value={rules[k] as string} aria-label={label} placeholder="off"
        onChange={(e) => setRules((r) => ({ ...r, [k]: e.target.value }))} />
    </label>
  );
  return (
    <form className="rollout-form" data-testid="rollout-form" onSubmit={(e) => { e.preventDefault(); submit(); }}>
      <div className="row gap wrap">
        <label>Version
          <select aria-label="Version to roll out" value={picked} onChange={(e) => setVersion(e.target.value)}>
            {others.map((v) => <option key={v.id} value={v.id}>v{v.semver}{v.message ? ` — ${v.message}` : ""}</option>)}
          </select>
        </label>
        <fieldset className="row gap rollout-mode">
          <legend className="visually-hidden">Kind of rollout</legend>
          <label><input type="radio" name={`mode-${deployment.id}`} checked={mode === "canary"} onChange={() => setMode("canary")} /> Canary</label>
          <label><input type="radio" name={`mode-${deployment.id}`} checked={mode === "shadow"} onChange={() => setMode("shadow")} /> Shadow</label>
        </fieldset>
        {mode === "canary" ? (
          <label title="The shares of new conversations it moves through, rising; at the last one you complete it">Steps (%)
            <input value={steps} aria-label="Steps (%)" onChange={(e) => setSteps(e.target.value)} />
          </label>
        ) : (
          <label title="The share of live runs run again on the candidate">Share of runs (%)
            <input type="number" min="1" max="100" value={share} aria-label="Share of runs (%)" onChange={(e) => setShare(e.target.value)} />
          </label>
        )}
      </div>
      <fieldset className="row gap wrap">
        <legend>Roll back on its own when (empty: that rule is off)</legend>
        {rule("min_runs", "After runs", "Finished candidate runs before any rule is judged")}
        {rule("error_points", "Error rate up (points)", "Its error rate is this many percentage points above live's")}
        {rule("guard_points", "Guard stops up (points)", "Guards stop this many percentage points more of its runs")}
        {rule("score_drop", "Score drop", "Its mean online score (0 to 1) is this much below live's", "0.01")}
        {rule("cost_more", t("rollout.costUp"), t("rollout.costUpHow"))}
        {rule("time_more", t("rollout.timeUp"), t("rollout.timeUpHow"))}
        {mode === "canary" && (
          <label><input type="checkbox" checked={rules.abort_on_eval_alert}
            onChange={(e) => setRules((r) => ({ ...r, abort_on_eval_alert: e.target.checked }))} /> {t("rollout.ownAlert")}</label>
        )}
        {mode === "canary" && rule("advance_after_minutes", "Next step after (min)", "A healthy canary moves on by itself after this long; it never completes by itself")}
      </fieldset>
      <label>Note <input value={message} aria-label="Note" maxLength={500} placeholder="what this version changes (optional)"
        onChange={(e) => setMessage(e.target.value)} /></label>
      <div className="row gap">
        <button type="submit" className="primary small" disabled={start.isPending}>{start.isPending ? "Checking…" : "Start rollout"}</button>
      </div>
      {invalid && <p className="error-text" role="alert">{invalid}</p>}
      {start.error && <p className="error-text" role="alert">{(start.error as Error).message}</p>}
      {start.error && can("admin") && checks?.some((c) => c.name === "evaluation" && !c.ok) && checks.every((c) => c.ok || c.name === "evaluation") && (
        <button type="button" className="small danger" onClick={async () => {
          const reason = await promptDialog({ title: "Start although the release gate fails?", body: "The reason goes to the audit log.", confirm: "Start anyway", danger: true, input: { label: "Reason", required: true } });
          if (reason?.trim()) submit(reason.trim());
        }}>Start anyway…</button>
      )}
      {checks && <CheckList checks={checks} testId="rollout-checklist" />}
    </form>
  );
}
