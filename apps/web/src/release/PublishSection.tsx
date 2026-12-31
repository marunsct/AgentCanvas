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
import { rich, useT } from "../i18n";
import type { WF } from "../ir/model";
import { sampleInput } from "../run/inputForm";
import { Link } from "react-router";
import { ApprovalSection, CheckList, onlyGateFailed } from "./ApprovalSection";
import { agreeToBreak } from "./Breaking";
import { ConnectSection } from "./ConnectSection";
import { DeploymentKeys } from "./DeploymentKeys";
import { DeploymentLimits } from "./DeploymentLimits";
import { DeploymentOAuth } from "./DeploymentOAuth";
import { goLiveKey } from "./GoLive";
import { EnvironmentLadder } from "./EnvironmentLadder";
import { RolloutSection } from "./RolloutSection";
import { SystemRecordSection } from "./SystemRecordSection";
import { confirmDialog, promptDialog } from "../ui/dialog";
import { ShownOnce } from "../ui/ShownOnce";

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
  const t = useT();
  const qc = useQueryClient();
  const [checks, setChecks] = useState<Check[] | null>(null);
  const [key, setKey] = useState<{ deployment: string; key: string } | null>(null);
  const [callbackSecret, setCallbackSecret] = useState<{ deployment: string; secret: string } | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [waiting, setWaiting] = useState<{ version: string; n: number; environment: string } | null>(null);
  const [live, setLive] = useState<{ environment: string; semver: string } | null>(null); // just published
  const org = useQuery({ queryKey: ["org-settings"], queryFn: () => apiFetch<OrgSettingsOut>("/org/settings") });
  const offered = org.data?.offered_environments ?? ["prod"];
  const [env, setEnv] = useState("prod");
  const target = offered.includes(env) ? env : offered[offered.length - 1];
  const served = { queryKey: ["deployments", wfId], queryFn: () => apiFetch<DeploymentOut[]>(`/workflows/${wfId}/deployments`) };
  const deps = useQuery(served);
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
      const live = (await qc.fetchQuery(served)).find((d) => d.environment === target && d.active); // as it is now
      if (live && !(await agreeToBreak(wfId, live, "draft"))) return null;
      return apiFetch<PublishOut | ReleasePendingOut>(`/workflows/${wfId}/publish`, { method: "POST", json: { environment: target, override_reason } });
    },
    onSuccess: (out) => {
      setChecks(out?.checklist ?? null);
      if (!out) return; // the person kept what is live
      if ("request" in out) {  // the environment's rule asks for approvals: the version is pinned and waits
        setWaiting({ version: out.request.semver, n: out.request.required_approvals, environment: out.request.environment });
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
      title: t("publish.rotate.title"), body: t("publish.rotate.body"), confirm: t("publish.rotate.confirm"), danger: true,
      input: { label: t("publish.rotate.hours"), value: "0", required: true },
    });
    if (hours === null) return;
    const overlap = Number(hours.trim());
    if (!Number.isInteger(overlap) || overlap < 0 || overlap > 720) {
      setActionError(t("publish.rotate.range"));
      return;
    }
    setActionError(null);
    try {
      const out = await apiFetch<{ api_key: string }>(`/deployments/${d.id}/rotate-key`, { method: "POST", json: { overlap_hours: overlap } });
      setKey({ deployment: d.id, key: out.api_key });
      refresh();
      void qc.invalidateQueries({ queryKey: ["deployment-keys", d.id] });
    } catch (e) {
      setActionError(t("publish.rotate.failed", { why: (e as Error).message }));
    }
  };
  const newCallbackSecret = async (d: DeploymentOut) => {
    if (!(await confirmDialog({
      title: t("publish.callback.title"), body: t("publish.callback.body"), confirm: t("publish.callback.confirm"),
    }))) return;
    setActionError(null);
    try {
      const out = await apiFetch<{ callback_secret: string }>(`/deployments/${d.id}/callback-secret`, { method: "POST" });
      setCallbackSecret({ deployment: d.id, secret: out.callback_secret });
    } catch (e) {
      setActionError(t("publish.callback.failed", { why: (e as Error).message }));
    }
  };
  const unpublish = async (d: DeploymentOut) => {
    // what starts runs of it, if that can be read: each stops with it
    const runs = await apiFetch<TriggerOut[]>(`/workflows/${wfId}/triggers`).then((all) => all.filter((x) => x.deployment_id === d.id && x.enabled), () => []);
    if (!(await confirmDialog({ title: t("publish.unpublish.title", { environment: d.environment }), body: t("publish.unpublish.body", { n: runs.length }), confirm: t("publish.unpublish.button"), danger: true }))) return;
    setActionError(null);
    try {
      await apiFetch(`/deployments/${d.id}`, { method: "DELETE" });
      setKey((k) => (k?.deployment === d.id ? null : k));
      setCallbackSecret((c) => (c?.deployment === d.id ? null : c));
      refresh();
    } catch (e) {
      setActionError(t("publish.unpublish.failed", { why: (e as Error).message }));
    }
  };
  return (
    <section className="publish" aria-label={t("publish.section")}>
      <h4>{t("publish.title")}</h4>
      {can("builder") && <div className="row gap publish-to">
      {offered.length > 1 && (
        <select aria-label={t("publish.environment")} value={target} onChange={(e) => setEnv(e.target.value)} className="env-select">
          {offered.map((e) => <option key={e} value={e}>{e}</option>)}
        </select>
      )}
      <button type="button" className="primary" disabled={publish.isPending} onClick={() => publish.mutate(undefined)}>
        {publish.isPending ? t("goLive.checking") : t("publish.to", { environment: target })}
      </button>
      </div>}
      {publish.error && <p className="error-text small" role="alert">{(publish.error as Error).message}</p>}
      {actionError && <p className="error-text small" role="alert">{actionError}</p>}
      {publish.error && can("admin") && onlyGateFailed(checks) && (
        <button type="button" className="small danger" onClick={async () => {
          const reason = await promptDialog({ title: t("publish.anyway.title"), body: t("publish.anyway.body"), confirm: t("publish.anyway.confirm"), danger: true, input: { label: t("publish.anyway.reason"), required: true } });
          if (reason?.trim()) publish.mutate(reason.trim());
        }}>{t("publish.anyway.button")}</button>
      )}
      {checks && <CheckList checks={checks} testId="publish-checklist" />}
      {checks && useEditor.getState().wf?.nodes.length === 0 && <p className="callout small" role="status" data-testid="publish-empty">{t("publish.empty")}</p>}
      {waiting && <p className="callout small" role="status" data-testid="publish-waiting">{t("publish.waiting", waiting)}</p>}
      {live && <Published {...live} />}
      {live && <DraftRunners key={`${live.environment} ${live.semver}`} wfId={wfId} environment={live.environment} semver={live.semver} />}
      {key && (
        <ShownOnce value={key.key} label={t("publish.keyName")} testId="api-key"
          more={<pre className="json small" data-testid="api-curl">{curlExample(location.origin, key.deployment, key.key, useEditor.getState().wf)}</pre>}>
          <b>{t("publish.keyName")}</b>
        </ShownOnce>
      )}
      {callbackSecret && (
        <ShownOnce value={callbackSecret.secret} label={t("publish.callback.name")} testId="callback-secret">
          {rich("publish.callback.shown", { secret: <b>{t("publish.callback.name")}</b>, field: <code>{'"callback_url"'}</code> })}{/* i18n-ignore: a field of the API */}
        </ShownOnce>
      )}
      <ApprovalSection wfId={wfId} />
      <EnvironmentLadder wfId={wfId} deployments={deps.data ?? []} onNewKey={(deployment, k) => setKey({ deployment, key: k })}
        environments={[...offered, ...(deps.data ?? []).map((d) => d.environment).filter((e) => !offered.includes(e))]} />
      <h4>{t("publish.deployments")}</h4>
      <ul className="version-list">
        {(deps.data ?? []).map((d) => (
          <li key={d.id} data-testid={`deployment-${d.environment}`}>
            <div className="row gap">
              <b>{d.environment}</b> {t("publish.version", { version: d.semver })} {!d.active && <span className="badge warn">{t("publish.unpublished")}</span>}
              <code className="small">{d.key_prefix}…</code>
              <span className="spacer" />
              {d.active && can("builder") && <button type="button" className="small" onClick={() => void rotate(d)}>{t("publish.rotate.button")}</button>}
              {d.active && can("builder") && <button type="button" className="small" onClick={() => void newCallbackSecret(d)}>{t("publish.callback.name")}</button>}
              {d.active && can("builder") && <button type="button" className="small danger" onClick={() => void unpublish(d)}>{t("publish.unpublish.button")}</button>}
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
  const t = useT();
  const go = (tab: "triggers" | "notify" | "share") => useUi.getState().setPublish(tab);
  return (
    <div className="callout ok small" role="status" data-testid="publish-done">
      <p>{rich("publish.done", { live: <b>{t("publish.doneLive", { version: semver, environment })}</b> })}</p>
      <ul className="next-steps">
        <li>{rich("publish.next.triggers", { link: <button type="button" className="link" onClick={() => go("triggers")}>{t("publish.next.triggersLink")}</button> })}</li>
        <li>{rich("publish.next.notify", { link: <button type="button" className="link" onClick={() => go("notify")}>{t("publish.next.notifyLink")}</button> })}</li>
        <li>{rich("publish.next.share", { link: <button type="button" className="link" onClick={() => go("share")}>{t("publish.next.shareLink")}</button> })}</li>
        <li>{rich("publish.next.live", { link: <Link to="/live" onClick={() => useUi.getState().setPublish(null)}>{t("publish.next.liveLink")}</Link> })}</li>
      </ul>
    </div>
  );
}
