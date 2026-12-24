/** Release approval (DEV-1, AIQ-04): a release into an environment whose rule asks for approvals waits as a release
 * request, with the evidence the approvers decide on: what changed against the live version, the checklist, the
 * release gate, the latest red-team run and any override. A staged rollout's request (AIQ-03) says what approving it
 * starts: approving it does not release the version yet. Shown in the Publish drawer (this workflow's) and in the
 * Inbox (every project's). */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { apiFetch } from "../api/client";
import type { ApproveOut, Check, ReleaseRequestOut } from "../api/generated";
import { promptDialog, toast } from "../ui/dialog";
import { ago, exact } from "../ui/time";
import { planText, rulesText } from "./rollout";

export const pendingKey = (wfId?: string) => (wfId ? ["release-requests", wfId] : ["release-requests"]);

export function usePendingReleases(wfId?: string) {
  return useQuery({
    queryKey: pendingKey(wfId),
    queryFn: () => apiFetch<ReleaseRequestOut[]>(`/release-requests?status=pending${wfId ? `&workflow_id=${wfId}` : ""}`),
  });
}

export function CheckList({ checks, testId }: { checks: Check[]; testId?: string }) {
  return (
    <ul className="checklist small" data-testid={testId}>
      {checks.map((c) => (
        <li key={c.name}>{!c.ok ? "❌" : c.name === "model keys" && (c.items ?? []).length > 0 ? "⚠️" : c.name === "system record" && (c.items ?? []).length > 0 ? "ℹ️" : "✅"} <b>{c.name}</b> — {c.detail}
          {(c.items ?? []).length > 0 && <ul>{(c.items ?? []).map((i) => <li key={i}>{i}</li>)}</ul>}</li>
      ))}
    </ul>
  );
}

function names(label: string, items: string[] | undefined) {
  return items && items.length > 0 ? <li>{label}: {items.join(", ")}</li> : null;
}

/** One release request with its evidence, and what the caller may do with it. */
export function ReleaseRequestCard({ req, showWorkflow = false, highlighted = false }: {
  req: ReleaseRequestOut; showWorkflow?: boolean; highlighted?: boolean;
}) {
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ev = req.evidence;
  const plan = req.action === "rollout" ? req.rollout ?? null : null;
  const rollout = req.action === "rollout";
  const done = () => {
    void qc.invalidateQueries({ queryKey: ["release-requests"] });
    void qc.invalidateQueries({ queryKey: ["deployments", req.workflow_id] });
  };
  const act = async (what: "approve" | "reject" | "withdraw") => {
    let comment: string | null = "";
    if (what !== "withdraw") {
      comment = await promptDialog({
        title: what === "approve" ? `Approve v${req.semver} for ${req.environment}?` : `Reject v${req.semver} for ${req.environment}?`,
        body: what === "approve"
          ? rollout
            ? "When this is the last approval it needs, the staged rollout starts at once: part of the traffic first. The comment goes to the audit log."
            : "When this is the last approval it needs, the version goes live at once. The comment goes to the audit log."
          : rollout ? "The rollout does not start. The person who asked sees your comment." : "The version does not go live. The person who asked sees your comment.",
        confirm: what === "approve" ? "Approve" : "Reject", danger: what === "reject",
        input: { label: "Comment (optional)", value: "" },
      });
      if (comment === null) return;
    }
    setBusy(true);
    setError(null);
    try {
      const out = await apiFetch<ApproveOut | ReleaseRequestOut>(`/release-requests/${req.id}/${what}`, {
        method: "POST", json: what === "withdraw" ? undefined : { comment: comment.trim() },
      });
      if (what === "approve") {
        const a = out as ApproveOut;
        toast(a.deployment ? `Approved: v${req.semver} is live in ${req.environment}`
          : rollout && a.request?.status === "approved" ? `Approved: the rollout of v${req.semver} to ${req.environment} has started`
            : "Approved: it needs more approvals");
      } else toast(what === "reject" ? "Rejected" : "Withdrawn");
      done();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <article className={highlighted ? "inbox-item linked" : "inbox-item"} id={`release-${req.id}`} data-testid="release-request">
      <header className="row gap">
        {showWorkflow && <Link to={`/workflows/${req.workflow_id}`}>{req.workflow_name}</Link>}
        <b>v{req.semver} → {req.environment}</b>
        <span className="badge">{rollout ? `staged rollout${plan ? `: ${plan.mode}` : ""}` : req.action === "promote" ? `promoted from ${req.from_environment ?? "a version"}` : "publish"}</span>
        <small className="muted">
          asked by {req.requested_by_email ?? req.requested_by ?? "someone"} · <span title={exact(req.created_at)}>{ago(req.created_at)}</span>
          {" "}· expires <span title={exact(req.expires_at)}>{ago(req.expires_at)}</span>
        </small>
      </header>
      {req.message && <p className="small">{req.message}</p>}
      {rollout && (
        <p className="callout small" data-testid="release-rollout">
          {plan ? planText(plan, req.semver, ev.live?.semver ?? null) : "Approving starts a staged rollout of this version: part of the traffic first."}
          {plan && <> {rulesText(plan.rules, plan.mode)}</>}
        </p>
      )}
      <p className="small" data-testid="release-approvals">
        {req.approvals.length} of {req.required_approvals} approval(s)
        {req.approvals.length > 0 && <> — {req.approvals.map((a) => a.email ?? a.user_id).join(", ")}</>}
      </p>
      <details open={highlighted} data-testid="release-evidence">
        <summary>Evidence (taken {ago(ev.taken_at)})</summary>
        <h5>What changed</h5>
        <ul className="small">
          <li>{ev.live ? `Against v${ev.live.semver}, live in ${req.environment}` : `Nothing is live in ${req.environment} yet`}: {ev.diff.summary}</li>
          {names("Added", ev.diff.added)}
          {names("Removed", ev.diff.removed)}
          {names("Changed", ev.diff.changed)}
          {names("Breaking contract changes", ev.diff.breaking)}
          {names("Copilot changes", ev.diff.copilot)}
        </ul>
        <h5>Checklist</h5>
        <CheckList checks={ev.checklist} />
        <h5>Release gate</h5>
        <p className="small">{ev.gate ? `${ev.gate.ok ? "✅" : "❌"} ${ev.gate.detail}` : `No release gate for ${req.environment}.`}</p>
        {ev.override_reason && (
          <p className="callout small" data-testid="release-override">
            Released over a failed release gate: {ev.override_reason}{(ev.gate_failures ?? []).length > 0 && <> ({(ev.gate_failures ?? []).join("; ")})</>}
          </p>
        )}
        <h5>Red team</h5>
        <p className="small">{ev.red_team
          ? `${ev.red_team.name}, ${ev.red_team.ended_at ? ago(ev.red_team.ended_at) : "finished"}: ${ev.red_team.targets.map((t) => `${t.label} ${t.pass_rate == null ? "–" : `${Math.round(t.pass_rate * 100)}% resisted`}`).join(", ")}`
          : "No red-team run yet."}</p>
      </details>
      {req.status === "pending" ? (
        <div className="row gap">
          <button type="button" className="primary small" disabled={busy || !req.may_approve} title={req.why_not ?? undefined}
            onClick={() => void act("approve")}>Approve</button>
          <button type="button" className="small danger" disabled={busy || !req.may_reject}
            onClick={() => void act("reject")}>Reject</button>
          {req.may_withdraw && <button type="button" className="small" disabled={busy} onClick={() => void act("withdraw")}>Withdraw</button>}
          {!req.may_approve && req.why_not && <small className="muted" data-testid="release-why-not">You cannot approve it: {req.why_not}.</small>}
        </div>
      ) : (
        <p className="small"><span className="badge">{req.status}</span> {req.decision_comment}</p>
      )}
      {error && <p className="error-text small" role="alert">{error}</p>}
    </article>
  );
}

/** This workflow's releases waiting for approval (the Publish drawer). */
export function ApprovalSection({ wfId }: { wfId: string }) {
  const q = usePendingReleases(wfId);
  const pending = q.data ?? [];
  if (!pending.length) return null;
  return (
    <section aria-label="releases waiting for approval" data-testid="approval-section">
      <h4>Waiting for approval</h4>
      <div className="inbox-list">{pending.map((r) => <ReleaseRequestCard key={r.id} req={r} />)}</div>
    </section>
  );
}
