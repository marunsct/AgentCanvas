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
import { rich, t, useT } from "../i18n";
import { noticeDialog, promptDialog, toast } from "../ui/dialog";
import { ShownOnce } from "../ui/ShownOnce";
import { ago, exact } from "../ui/time";
import { CodeChanges } from "./CodeChanges";
import { planText, rulesText } from "./rollout";

export const pendingKey = (wfId?: string) => (wfId ? ["release-requests", wfId] : ["release-requests"]);

export function usePendingReleases(wfId?: string) {
  return useQuery({
    queryKey: pendingKey(wfId),
    queryFn: () => apiFetch<ReleaseRequestOut[]>(`/release-requests?status=pending${wfId ? `&workflow_id=${wfId}` : ""}`),
  });
}

/** Checks that let a release pass and still have something to say: what breaks for callers, a model without a key. */
const WARNS = ["model keys", "contract"];

/** Whether a refused release failed only its release gate: an admin may then release it with a reason. */
export const onlyGateFailed = (checks: Check[] | null | undefined): boolean =>
  !!checks?.some((c) => c.name === "evaluation" && !c.ok) && checks.every((c) => c.ok || c.name === "evaluation");

export function CheckList({ checks, testId }: { checks: Check[]; testId?: string }) {
  return (
    <ul className="checklist small" data-testid={testId}>
      {checks.map((c) => (
        // i18n-ignore: icons
        <li key={c.name}>{!c.ok ? "❌" : WARNS.includes(c.name) && (c.items ?? []).length > 0 ? "⚠️" : c.name === "system record" && (c.items ?? []).length > 0 ? "ℹ️" : "✅"} <b>{c.name}</b> — {c.detail}
          {(c.items ?? []).length > 0 && <ul>{(c.items ?? []).map((i) => <li key={i}>{i}</li>)}</ul>}</li>
      ))}
    </ul>
  );
}

function names(label: string, items: string[] | undefined) {
  return items && items.length > 0 ? <li>{t("release.request.list", { label, items: items.join(", ") })}</li> : null;
}

/** One release request with its evidence, and what the caller may do with it. */
export function ReleaseRequestCard({ req, showWorkflow = false, highlighted = false }: {
  req: ReleaseRequestOut; showWorkflow?: boolean; highlighted?: boolean;
}) {
  const t = useT();
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ev = req.evidence;
  const plan = req.action === "rollout" ? req.rollout ?? null : null;
  const rollout = req.action === "rollout";
  const done = () => {
    void qc.invalidateQueries({ queryKey: ["release-requests"] });
    void qc.invalidateQueries({ queryKey: ["deployments", req.workflow_id] });
    void qc.invalidateQueries({ queryKey: ["go-live", req.workflow_id] });
    void qc.invalidateQueries({ queryKey: ["live"] });
  };
  const act = async (what: "approve" | "reject" | "withdraw") => {
    let comment: string | null = "";
    if (what !== "withdraw") {
      comment = await promptDialog({
        title: what === "approve" ? t("release.request.approveTitle", { version: req.semver, environment: req.environment }) : t("release.request.rejectTitle", { version: req.semver, environment: req.environment }),
        body: what === "approve"
          ? rollout
            ? t("release.request.approveRollout")
            : t("release.request.approveLive")
          : rollout ? t("release.request.rejectRollout") : t("release.request.rejectLive"),
        confirm: what === "approve" ? t("release.request.approve") : t("release.request.reject"), danger: what === "reject",
        input: { label: t("release.request.comment"), value: "" },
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
        toast(a.deployment ? t("release.request.live", { version: req.semver, environment: req.environment })
          : rollout && a.request?.status === "approved" ? t("release.request.rolling", { version: req.semver, environment: req.environment })
            : t("release.request.needsMore"));
        // the first release of an environment makes its key; this card is gone once the list is read again
        if (a.api_key) {
          void noticeDialog({
            title: t("release.request.keyTitle", { environment: req.environment }), confirm: t("notify.webhook.done"),
            body: <ShownOnce value={a.api_key} label={t("publish.keyName")} testId="release-key">{t("release.request.key")}</ShownOnce>,
          });
        }
      } else toast(what === "reject" ? t("release.request.rejected") : t("release.request.withdrawn"));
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
        {/* i18n-ignore: a version number */}
        <b>v{req.semver} → {req.environment}</b>
        <span className="badge">{rollout ? (plan ? t("release.request.kind.rolloutMode", { mode: plan.mode }) : t("release.request.kind.rollout"))
          : req.action !== "promote" ? t("release.request.kind.publish")
            : req.from_environment ? t("release.request.kind.promote", { environment: req.from_environment }) : t("release.request.kind.promoteAny")}</span>
        <small className="muted">
          {rich("release.request.askedBy", {
            who: req.requested_by_email ?? req.requested_by ?? t("release.request.someone"),
            when: <span title={exact(req.created_at)}>{ago(req.created_at)}</span>,
            expires: exact(req.expires_at), // ahead of now: `ago` reads it as "just now"
          })}
        </small>
      </header>
      {req.message && <p className="small">{req.message}</p>}
      {rollout && (
        <p className="callout small" data-testid="release-rollout">
          {plan ? planText(plan, req.semver, ev.live?.semver ?? null) : t("release.request.startsRollout")}
          {plan && <> {rulesText(plan.rules, plan.mode)}</>}
        </p>
      )}
      <p className="small" data-testid="release-approvals">
        {t("release.request.approvals", { n: req.approvals.length, needed: req.required_approvals })}
        {req.approvals.length > 0 && <> — {req.approvals.map((a) => a.email ?? a.user_id).join(", ")}</>}
      </p>
      <details open={highlighted} data-testid="release-evidence">
        <summary>{t("release.request.evidence", { when: ago(ev.taken_at) })}</summary>
        <h5>{t("release.request.changed")}</h5>
        <ul className="small">
          <li>{ev.live
            ? t("release.request.against", { version: ev.live.semver, environment: req.environment, summary: ev.diff.summary })
            : t("release.request.nothingLive", { environment: req.environment, summary: ev.diff.summary })}</li>
          {names(t("release.request.added"), ev.diff.added)}
          {names(t("release.request.removed"), ev.diff.removed)}
          {names(t("release.request.modified"), ev.diff.changed)}
          {names(t("release.request.breaking"), ev.diff.breaking)}
          {names(t("release.request.copilot"), ev.diff.copilot)}
        </ul>
        {ev.diff.code && <>
          <h5>{t("release.code.title")}</h5>
          <CodeChanges code={ev.diff.code} wfId={req.workflow_id} before={ev.live?.id ?? "draft"} after={req.version_id} />
        </>}
        <h5>{t("release.request.checklist")}</h5>
        <CheckList checks={ev.checklist} />
        <h5>{t("release.request.gate")}</h5>
        <p className="small">{ev.gate ? `${ev.gate.ok ? "✅" : "❌"} ${ev.gate.detail}` : t("release.request.noGate", { environment: req.environment })}</p>
        {ev.override_reason && (
          <p className="callout small" data-testid="release-override">
            {t("release.request.override", { why: ev.override_reason })}{(ev.gate_failures ?? []).length > 0 && <> ({(ev.gate_failures ?? []).join("; ")})</>}
          </p>
        )}
        <h5>{t("release.request.redTeam")}</h5>
        <p className="small">{ev.red_team
          ? t("release.request.redTeamRun", {
            name: ev.red_team.name, when: ev.red_team.ended_at ? ago(ev.red_team.ended_at) : t("release.request.finished"),
            targets: ev.red_team.targets.map((x) => (x.pass_rate == null ? t("release.request.notMeasured", { target: x.label })
              : t("release.request.resisted", { target: x.label, rate: Math.round(x.pass_rate * 100) }))).join(", "),
          })
          : t("release.request.noRedTeam")}</p>
      </details>
      {req.status === "pending" ? (
        <div className="row gap">
          <button type="button" className="primary small" disabled={busy || !req.may_approve} title={req.why_not ?? undefined}
            onClick={() => void act("approve")}>{t("release.request.approve")}</button>
          <button type="button" className="small danger" disabled={busy || !req.may_reject}
            onClick={() => void act("reject")}>{t("release.request.reject")}</button>
          {req.may_withdraw && <button type="button" className="small" disabled={busy} onClick={() => void act("withdraw")}>{t("release.request.withdraw")}</button>}
          {!req.may_approve && req.why_not && <small className="muted" data-testid="release-why-not">{t("release.request.whyNot", { why: req.why_not })}</small>}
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
  const t = useT();
  const q = usePendingReleases(wfId);
  const pending = q.data ?? [];
  if (!pending.length) return null;
  return (
    <section aria-label={t("release.request.waitingLabel")} data-testid="approval-section">
      <h4>{t("release.request.waiting")}</h4>
      <div className="inbox-list">{pending.map((r) => <ReleaseRequestCard key={r.id} req={r} />)}</div>
    </section>
  );
}
