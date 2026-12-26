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
import { msg, rich, useT } from "../i18n";
import { confirmDialog, promptDialog, toast } from "../ui/dialog";
import { ago, exact } from "../ui/time";
import { CheckList, onlyGateFailed } from "./ApprovalSection";
import { agreeToBreak } from "./Breaking";
import { DEFAULT_RULES, describe, parseSteps, pct, rulesOf, rulesText, type RulesForm } from "./rollout";

export const ROLLING = ["pending", "active"];
const POLL_MS = 15_000; // the controller compares every 30 s
const STATUS: Record<string, string> = {
  pending: msg("rollout.status.pending"), active: msg("rollout.status.active"), completed: msg("rollout.status.completed"),
  aborted: msg("rollout.status.aborted"), rolled_back: msg("rollout.status.rolledBack"), cancelled: msg("rollout.status.cancelled"),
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
  const t = useT();
  const qc = useQueryClient();
  const key = ["rollout", deployment.id];
  const history = useInfiniteQuery({
    queryKey: ["rollouts", deployment.id],
    queryFn: ({ pageParam }) => apiFetch<RolloutPage>(`/deployments/${deployment.id}/rollouts?limit=10${pageParam ? `&cursor=${encodeURIComponent(pageParam)}` : ""}`),
    initialPageParam: "",
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
  // asked only when there is one: without, the server answers 404, which the browser logs as an error
  const had = (history.data?.pages[0]?.items.length ?? 0) > 0;
  const current = useQuery({
    queryKey: key, queryFn: () => latest(deployment.id), enabled: had,
    refetchInterval: (q) => (q.state.data && ROLLING.includes(q.state.data.status) ? POLL_MS : false),
  });
  const failed = (history.error ?? current.error) as Error | null;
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
      <summary>{ro && rolling ? t("rollout.titleStatus", { status: t(STATUS[ro.status]) }) : t("rollout.title")}</summary>
      <p>
        {rich("rollout.intro", {
          environment: deployment.environment, version: deployment.semver,
          canary: <b>{t("rollout.introCanary")}</b>, shadow: <b>{t("rollout.introShadow")}</b>,
        })}
      </p>
      {failed && <p className="error-text" role="alert">{failed.message}</p>}
      {history.isPending || (had && current.isPending) ? <p className="muted" role="status">{t("common.loading")}</p>
        : ro && rolling ? <Current ro={ro} onChange={refresh} />
          : can("builder") && <StartForm deployment={deployment} wfId={wfId} onStarted={refresh} />}
      {past.length > 0 && (
        <>
          <h5>{t("rollout.before")}</h5>
          <ul className="version-list" data-testid="rollout-history">
            {past.map((r) => (
              <li key={r.id}>
                <span className={`badge${r.status === "completed" ? " ok" : r.status === "rolled_back" ? " warn" : ""}`}>{t(STATUS[r.status] ?? r.status)}</span>{" "}
                {t("rollout.past", { mode: r.mode, candidate: r.candidate_semver, live: r.live_semver ?? "?" })}{" "}
                <small className="muted" title={exact(r.ended_at ?? r.created_at)}>{ago(r.ended_at ?? r.created_at)}</small>
                {r.reason && <div className="muted">{r.reason}</div>}
              </li>
            ))}
          </ul>
          {history.hasNextPage && (
            <button type="button" className="link small" disabled={history.isFetchingNextPage} onClick={() => void history.fetchNextPage()}>
              {t("rollout.older")}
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
    [t("rollout.stats.runs"), (a) => String(a.runs)],
    [t("rollout.stats.errors"), (a) => `${pct(a.error_rate)} (${a.errors})${between(a.error_interval)}`],
    [t("rollout.stats.guards"), (a) => `${pct(a.guard_block_rate)} (${a.guard_blocked})${between(a.guard_block_interval)}`],
    [t("rollout.stats.score"), (a) => (a.mean_score == null ? "–" : t("rollout.stats.scores", { mean: a.mean_score.toFixed(2), n: a.scored }))],
    [t("rollout.cost"), (a) => (a.mean_cost_usd == null ? "–" : `$${a.mean_cost_usd.toFixed(4)}`)],
    [t("rollout.time"), (a) => (a.mean_seconds == null ? "–" : `${a.mean_seconds.toFixed(1)} s`)],
  ];
  return (
    <table className="table" data-testid="rollout-stats">
      <thead><tr><th /><th>{t("rollout.stats.live", { version: liveSemver })}</th><th>{t("rollout.stats.candidate", { version: candidateSemver })}</th></tr></thead>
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
      toast(what === "abort" ? t("rollout.stopped")
        : out.status === "completed" ? t("rollout.live", { version: out.candidate_semver, environment: out.environment })
          : t("rollout.now", { percent: out.percent }));
      onChange();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const advance = async () => {
    if (last && !(await confirmDialog({
      title: t("rollout.completeTitle", { version: ro.candidate_semver, environment: ro.environment }),
      body: t("rollout.completeBody"),
      confirm: t("rollout.completeConfirm"),
    }))) return;
    await post("advance", {});
  };
  const abort = async () => {
    const reason = await promptDialog({
      title: ro.status === "pending" ? t("rollout.withdrawTitle") : t("rollout.stopTitle"),
      body: ro.status === "pending"
        ? t("rollout.withdrawBody")
        : ro.live_semver ? t("rollout.stopBody", { version: ro.live_semver }) : t("rollout.stopBodyNoLive"),
      confirm: ro.status === "pending" ? t("rollout.withdraw") : t("rollout.stop"), danger: true,
      input: { label: t("rollout.why"), value: "" },
    });
    if (reason === null) return;
    await post("abort", { reason: reason.trim() });
  };
  const cmp = ro.comparison;
  return (
    <div data-testid="rollout-current">
      <p>
        <span className={`badge${ro.status === "pending" ? " warn" : ""}`}>{t(STATUS[ro.status])}</span>{" "}
        <b>{describe(ro)}</b>
        {ro.started_at && <> · {rich("rollout.started", { when: <span title={exact(ro.started_at)}>{ago(ro.started_at)}</span> })}</>}
      </p>
      {ro.message && <p className="muted">{ro.message}</p>}
      {ro.status === "pending" && (
        <p className="callout small" data-testid="rollout-pending">
          {ro.release_request_id
            ? rich("rollout.pendingLink", { link: <Link to={`/inbox?release=${ro.release_request_id}`}>{t("rollout.seeInbox")}</Link> })
            : t("rollout.pending")}
        </p>
      )}
      {cmp && (
        <>
          <Stats live={cmp.live} candidate={cmp.candidate} liveSemver={ro.live_semver ?? "?"} candidateSemver={ro.candidate_semver} />
          {cmp.breach ? <p className="error-text" role="alert" data-testid="rollout-breach">{t("rollout.breach", { what: cmp.breach })}</p>
            : cmp.waiting_for ? <p className="muted" data-testid="rollout-waiting">{cmp.judged ? t("rollout.waitingScores", { what: cmp.waiting_for }) : t("rollout.tooEarly", { what: cmp.waiting_for })}</p>
              : <p className="muted">{t("rollout.healthy")}</p>}
        </>
      )}
      <p className="muted">{rulesText(ro.rules, ro.mode)}</p>
      {can("builder") && (
        <div className="row gap">
          <button type="button" className="primary small" disabled={busy || ro.status !== "active"} onClick={() => void advance()}>
            {last ? t("rollout.complete", { version: ro.candidate_semver }) : t("rollout.moveTo", { percent: ro.steps[ro.step + 1] })}
          </button>
          <button type="button" className="small danger" disabled={busy} onClick={() => void abort()}>
            {ro.status === "pending" ? t("rollout.withdraw") : t("rollout.stop")}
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
    mutationFn: async (override_reason?: string) => {
      // part of the callers get the candidate at once: what breaks for them is asked about first
      if (mode === "canary" && !(await agreeToBreak(wfId, deployment, picked))) return null;
      const body: RolloutIn = { version: picked, mode, rules: rulesOf(rules), message: message.trim(), override_reason };
      if (mode === "canary") body.steps = parseSteps(steps) as RolloutIn["steps"];
      else body.percent = Math.min(100, Math.max(1, Math.floor(Number(share) || 100)));
      return apiFetch<RolloutOut>(`/deployments/${deployment.id}/rollout`, { method: "POST", json: body });
    },
    onSuccess: (out) => {
      setChecks(null);
      if (!out) return;
      toast(out.status === "pending" ? t("rollout.waits") : t("rollout.begun", { percent: out.percent }));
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
  if (versions.isPending) return <p className="muted" role="status">{t("rollout.loadingVersions")}</p>;
  if (!others.length) return <p className="muted" data-testid="rollout-no-version">{t("rollout.noVersion")}</p>;
  const rule = (k: keyof RulesForm, label: string, title: string, step = "1") => (
    <label title={title}>{label}
      <input type="number" min="0" step={step} value={rules[k] as string} aria-label={label} placeholder={t("rollout.ruleOff")}
        onChange={(e) => setRules((r) => ({ ...r, [k]: e.target.value }))} />
    </label>
  );
  return (
    <form className="rollout-form" data-testid="rollout-form" onSubmit={(e) => { e.preventDefault(); submit(); }}>
      <div className="row gap wrap">
        <label>{t("rollout.version")}
          <select aria-label={t("rollout.versionLabel")} value={picked} onChange={(e) => setVersion(e.target.value)}>
            {/* i18n-ignore: a version number and its own note */}
            {others.map((v) => <option key={v.id} value={v.id}>v{v.semver}{v.message ? ` — ${v.message}` : ""}</option>)}
          </select>
        </label>
        <fieldset className="row gap rollout-mode">
          <legend className="visually-hidden">{t("rollout.kind")}</legend>
          <label><input type="radio" name={`mode-${deployment.id}`} checked={mode === "canary"} onChange={() => setMode("canary")} /> {t("rollout.canary")}</label>
          <label><input type="radio" name={`mode-${deployment.id}`} checked={mode === "shadow"} onChange={() => setMode("shadow")} /> {t("rollout.shadow")}</label>
        </fieldset>
        {mode === "canary" ? (
          <label title={t("rollout.stepsHint")}>{t("rollout.stepsLabel")}
            <input value={steps} aria-label={t("rollout.stepsLabel")} onChange={(e) => setSteps(e.target.value)} />
          </label>
        ) : (
          <label title={t("rollout.shareHint")}>{t("rollout.share")}
            <input type="number" min="1" max="100" value={share} aria-label={t("rollout.share")} onChange={(e) => setShare(e.target.value)} />
          </label>
        )}
      </div>
      <fieldset className="row gap wrap">
        <legend>{t("rollout.rules")}</legend>
        {rule("min_runs", t("rollout.form.runs"), t("rollout.form.runsHint"))}
        {rule("error_points", t("rollout.form.errors"), t("rollout.form.errorsHint"))}
        {rule("guard_points", t("rollout.form.guards"), t("rollout.form.guardsHint"))}
        {rule("score_drop", t("rollout.form.score"), t("rollout.form.scoreHint"), "0.01")}
        {rule("cost_more", t("rollout.costUp"), t("rollout.costUpHow"))}
        {rule("time_more", t("rollout.timeUp"), t("rollout.timeUpHow"))}
        {mode === "canary" && (
          <label><input type="checkbox" checked={rules.abort_on_eval_alert}
            onChange={(e) => setRules((r) => ({ ...r, abort_on_eval_alert: e.target.checked }))} /> {t("rollout.ownAlert")}</label>
        )}
        {mode === "canary" && rule("advance_after_minutes", t("rollout.form.next"), t("rollout.form.nextHint"))}
      </fieldset>
      <label>{t("rollout.note")} <input value={message} aria-label={t("rollout.note")} maxLength={500} placeholder={t("rollout.notePlaceholder")}
        onChange={(e) => setMessage(e.target.value)} /></label>
      <div className="row gap">
        <button type="submit" className="primary small" disabled={start.isPending}>{start.isPending ? t("rollout.checking") : t("rollout.start")}</button>
      </div>
      {invalid && <p className="error-text" role="alert">{invalid}</p>}
      {start.error && <p className="error-text" role="alert">{(start.error as Error).message}</p>}
      {start.error && can("admin") && onlyGateFailed(checks) && (
        <button type="button" className="small danger" onClick={async () => {
          const reason = await promptDialog({
            title: t("rollout.anywayTitle"), body: t("rollout.anywayBody"), confirm: t("rollout.anywayConfirm"), danger: true,
            input: { label: t("rollout.reason"), required: true },
          });
          if (reason?.trim()) submit(reason.trim());
        }}>{t("rollout.anyway")}</button>
      )}
      {checks && <CheckList checks={checks} testId="rollout-checklist" />}
    </form>
  );
}
