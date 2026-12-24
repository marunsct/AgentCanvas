/** Publish (M6-T4): pre-publish checklist, the API key (shown once), deployments with their keys (E-8), rotate /
 * unpublish, the secret that signs their run callbacks (shown once), their staged rollouts (AIQ-03) and their
 * AI-system records (E-13). Their share
 * links (S23) are the Publish drawer's own tab. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { ApiError, apiFetch } from "../api/client";
import type { Check, DeploymentOut, OrgSettingsOut, PublishOut, ReleasePendingOut, TriggerOut } from "../api/generated";
import { can, useCan } from "../api/session";
import { useEditor } from "../editor/store";
import { useUi } from "../editor/ui";
import { useT } from "../i18n";
import type { WF } from "../ir/model";
import { sampleInput } from "../run/inputForm";
import { Link } from "react-router";
import { ApprovalSection, CheckList } from "./ApprovalSection";
import { ConnectSection } from "./ConnectSection";
import { DeploymentKeys } from "./DeploymentKeys";
import { DeploymentLimits } from "./DeploymentLimits";
import { DeploymentOAuth } from "./DeploymentOAuth";
import { goLiveKey } from "./GoLive";
import { EnvironmentLadder } from "./EnvironmentLadder";
import { RolloutSection } from "./RolloutSection";
import { SystemRecordSection } from "./SystemRecordSection";
import { confirmDialog, promptDialog } from "../ui/dialog";

/** The first call to a published workflow, ready to paste: its sample input (a template's, else the input fields
 * empty), so the call runs as the editor's Run tab would. Single quotes in it are escaped for the shell. */
export function curlExample(origin: string, deployment: string, key: string, wf: WF | null | undefined): string {
  const input: unknown = wf ? JSON.parse(sampleInput(wf)) : {};
  const body = JSON.stringify({ input }).replace(/'/g, "'\\''");
  return `curl -X POST ${origin}/api/v1/deployments/${deployment}/runs/wait \\
  -H "Authorization: Bearer ${key}" -H "content-type: application/json" \\
  -d '${body}'`;
}

export function PublishSection({ wfId }: { wfId: string }) {
  const qc = useQueryClient();
  const [checks, setChecks] = useState<Check[] | null>(null);
  const [key, setKey] = useState<{ deployment: string; key: string } | null>(null);
  const [callbackSecret, setCallbackSecret] = useState<{ deployment: string; secret: string } | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [waiting, setWaiting] = useState<string | null>(null);
  const [live, setLive] = useState<{ environment: string; semver: string } | null>(null); // just published
  const org = useQuery({ queryKey: ["org-settings"], queryFn: () => apiFetch<OrgSettingsOut>("/org/settings") });
  const offered = org.data?.offered_environments ?? ["prod"];
  const [env, setEnv] = useState("prod");
  const target = offered.includes(env) ? env : offered[offered.length - 1];
  const deps = useQuery({ queryKey: ["deployments", wfId], queryFn: () => apiFetch<DeploymentOut[]>(`/workflows/${wfId}/deployments`) });
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["deployments", wfId] });
    void qc.invalidateQueries({ queryKey: ["versions", wfId] });
    void qc.invalidateQueries({ queryKey: ["test-cases", wfId] });
    void qc.invalidateQueries({ queryKey: goLiveKey(wfId) }); // its checklist said "publish it first" until reopened
    void qc.invalidateQueries({ queryKey: ["live"] }); // the Live page and Home's status columns
  };
  const publish = useMutation({
    mutationFn: async (override_reason?: string) => {
      await useEditor.getState().flush();
      return apiFetch<PublishOut | ReleasePendingOut>(`/workflows/${wfId}/publish`, { method: "POST", json: { environment: target, override_reason } });
    },
    onSuccess: (out) => {
      setChecks(out.checklist ?? []);
      if ("request" in out) {  // the environment's rule asks for approvals: the version is pinned and waits
        setWaiting(`v${out.request.semver} waits for ${out.request.required_approvals} approval(s) before it goes live in ${out.request.environment}.`);
        void qc.invalidateQueries({ queryKey: ["release-requests"] });
      } else {
        setWaiting(null);
        setLive({ environment: out.deployment.environment, semver: out.deployment.semver });
        if (out.api_key) setKey({ deployment: out.deployment.id, key: out.api_key });
      }
      refresh();
    },
    onError: (e) => { setChecks(e instanceof ApiError ? (e.problem.checklist as Check[] | undefined) ?? null : null); refresh(); },
  });
  const rotate = async (d: DeploymentOut) => {
    const hours = await promptDialog({
      title: "Issue a new key?",
      body: "The deployment's other keys stop working after the number of hours you enter: 0 stops them now, more gives callers time to move to the new key.",
      confirm: "Issue a new key", danger: true,
      input: { label: "Hours the current keys keep working", value: "0", required: true },
    });
    if (hours === null) return;
    const overlap = Number(hours.trim());
    if (!Number.isInteger(overlap) || overlap < 0 || overlap > 720) {
      setActionError("Enter a whole number of hours from 0 to 720.");
      return;
    }
    setActionError(null);
    try {
      const out = await apiFetch<{ api_key: string }>(`/deployments/${d.id}/rotate-key`, { method: "POST", json: { overlap_hours: overlap } });
      setKey({ deployment: d.id, key: out.api_key });
      refresh();
      void qc.invalidateQueries({ queryKey: ["deployment-keys", d.id] });
    } catch (e) {
      setActionError(`Could not rotate the key: ${(e as Error).message}`);
    }
  };
  const newCallbackSecret = async (d: DeploymentOut) => {
    if (!(await confirmDialog({
      title: "Create a callback secret?",
      body: "It signs the callbacks this deployment's runs send when they end. A secret made before stops signing them immediately.",
      confirm: "Create secret",
    }))) return;
    setActionError(null);
    try {
      const out = await apiFetch<{ callback_secret: string }>(`/deployments/${d.id}/callback-secret`, { method: "POST" });
      setCallbackSecret({ deployment: d.id, secret: out.callback_secret });
    } catch (e) {
      setActionError(`Could not create the callback secret: ${(e as Error).message}`);
    }
  };
  const unpublish = async (d: DeploymentOut) => {
    if (!(await confirmDialog({ title: `Unpublish ${d.environment}?`, body: "Calls with its key will be refused.", confirm: "Unpublish", danger: true }))) return;
    setActionError(null);
    try {
      await apiFetch(`/deployments/${d.id}`, { method: "DELETE" });
      setKey((k) => (k?.deployment === d.id ? null : k));
      setCallbackSecret((c) => (c?.deployment === d.id ? null : c));
      refresh();
    } catch (e) {
      setActionError(`Could not unpublish: ${(e as Error).message}`);
    }
  };
  return (
    <section className="publish" aria-label="publish">
      <h4>Publish</h4>
      {can("builder") && offered.length > 1 && (
        <select aria-label="environment" value={target} onChange={(e) => setEnv(e.target.value)} className="env-select">
          {offered.map((e) => <option key={e} value={e}>{e}</option>)}
        </select>
      )}
      {can("builder") && <button type="button" className="primary" disabled={publish.isPending} onClick={() => publish.mutate(undefined)}>
        {publish.isPending ? "Checking…" : `Publish to ${target}`}
      </button>}
      {publish.error && <p className="error-text small" role="alert">{(publish.error as Error).message}</p>}
      {actionError && <p className="error-text small" role="alert">{actionError}</p>}
      {publish.error && can("admin") && checks?.some((c) => c.name === "evaluation" && !c.ok) && checks.every((c) => c.ok || c.name === "evaluation") && (
        <button type="button" className="small danger" onClick={async () => {
          const reason = await promptDialog({ title: "Publish although the release gate fails?", body: "The reason goes to the audit log.", confirm: "Publish anyway", danger: true, input: { label: "Reason", required: true } });
          if (reason?.trim()) publish.mutate(reason.trim());
        }}>Publish anyway…</button>
      )}
      {checks && <CheckList checks={checks} testId="publish-checklist" />}
      {waiting && <p className="callout small" role="status" data-testid="publish-waiting">{waiting} Approvers see it in their Inbox.</p>}
      {live && <Published {...live} />}
      {live && <DraftRunners key={`${live.environment} ${live.semver}`} wfId={wfId} environment={live.environment} semver={live.semver} />}
      {key && (
        <div className="key-box" data-testid="api-key">
          <p className="small"><b>API key</b> (shown once — copy it now):</p>
          <code className="mono">{key.key}</code>
          <pre className="json small" data-testid="api-curl">{curlExample(location.origin, key.deployment, key.key, useEditor.getState().wf)}</pre>
        </div>
      )}
      {callbackSecret && (
        <div className="key-box" data-testid="callback-secret">
          <p className="small"><b>Callback secret</b> (shown once — copy it now). Check each callback&apos;s
            X-AgentCanvas-Signature with it; runs ask for a callback with <code>&quot;callback_url&quot;</code>.</p>
          <code className="mono">{callbackSecret.secret}</code>
        </div>
      )}
      <ApprovalSection wfId={wfId} />
      <EnvironmentLadder wfId={wfId} deployments={deps.data ?? []}
        environments={[...offered, ...(deps.data ?? []).map((d) => d.environment).filter((e) => !offered.includes(e))]} />
      <h4>Deployments</h4>
      <ul className="version-list">
        {(deps.data ?? []).map((d) => (
          <li key={d.id} data-testid={`deployment-${d.environment}`}>
            <div className="row gap">
              <b>{d.environment}</b> v{d.semver} {!d.active && <span className="badge warn">unpublished</span>}
              <code className="small">{d.key_prefix}…</code>
              <span className="spacer" />
              {d.active && can("builder") && <button type="button" className="small" onClick={() => void rotate(d)}>Rotate key</button>}
              {d.active && can("builder") && <button type="button" className="small" onClick={() => void newCallbackSecret(d)}>Callback secret</button>}
              {d.active && can("builder") && <button type="button" className="small danger" onClick={() => void unpublish(d)}>Unpublish</button>}
            </div>
            {d.active && can("builder") && <DeploymentKeys deployment={d} onNewKey={(k) => setKey({ deployment: d.id, key: k })} />}
            {d.active && can("builder") && <DeploymentOAuth deployment={d} />}
            {d.active && can("builder") && <DeploymentLimits deployment={d} />}
            {d.active && <RolloutSection deployment={d} wfId={wfId} />}
            {d.active && <ConnectSection deployment={d} apiKey={key?.deployment === d.id ? key.key : undefined} />}
            <SystemRecordSection deployment={d} />
          </li>
        ))}
      </ul>
    </section>
  );
}

/** After a publish: the triggers and forms that still run the draft (P3), and one button to let them run what was just
 * published instead. Without it a later edit of the draft would change what the public form does. */
function DraftRunners({ wfId, environment, semver }: { wfId: string; environment: string; semver: string }) {
  const t = useT();
  const qc = useQueryClient();
  const canBuild = useCan("builder");
  const triggers = useQuery({ queryKey: ["triggers", wfId], queryFn: () => apiFetch<TriggerOut[]>(`/workflows/${wfId}/triggers`) });
  const drafts = (triggers.data ?? []).filter((x) => !x.deployment_id);
  const bind = useMutation({
    mutationFn: async () => {
      for (const x of drafts) await apiFetch(`/triggers/${x.id}`, { method: "PATCH", json: { environment } });
    },
    onSettled: () => {
      for (const key of [["triggers", wfId], goLiveKey(wfId), ["live"], ["draft-triggers"]]) void qc.invalidateQueries({ queryKey: key });
    },
  });
  if (bind.isSuccess) return <p className="ok-text small" role="status" data-testid="publish-bound">{t("publish.draft.bound", { environment, version: semver })}</p>;
  if (!drafts.length) return null;
  const kinds = [...new Set(drafts.map((x) => x.kind))].map((k) => t("publish.draft.kind", { kind: k })).join(", ");
  return (
    <div className="callout small" role="note" data-testid="publish-drafts">
      <p>{t("publish.draft.note", { n: drafts.length, kinds })}</p>
      {canBuild && <button type="button" className="primary small" disabled={bind.isPending} data-testid="publish-bind" onClick={() => bind.mutate()}>
        {t("publish.draft.bind", { environment, version: semver })}</button>}
      {bind.error && <p className="error-text" role="alert">{t("goLive.fixFailed", { why: (bind.error as Error).message })}</p>}
    </div>
  );
}

/** After a publish: it is live, and what usually comes next — start it from outside, send its results and failures
 * to people, share it, see it on Live. */
function Published({ environment, semver }: { environment: string; semver: string }) {
  const go = (tab: "triggers" | "notify" | "share") => useUi.getState().setPublish(tab);
  return (
    <div className="callout ok small" role="status" data-testid="publish-done">
      <p><b>v{semver} is live in {environment}.</b> What next?</p>
      <ul className="next-steps">
        <li><button type="button" className="link" onClick={() => go("triggers")}>Start it from outside</button>: a webhook
          any app can call (GitHub, Stripe, a form…) or a schedule</li>
        <li><button type="button" className="link" onClick={() => go("notify")}>Send its results and failures</button> to
          e-mail, Slack, Teams or a webhook</li>
        <li><button type="button" className="link" onClick={() => go("share")}>Share it</button> as a chat page or a
          website widget</li>
        <li><Link to="/live" onClick={() => useUi.getState().setPublish(null)}>See it on Live</Link>, with every other
          published workflow</li>
      </ul>
    </div>
  );
}
