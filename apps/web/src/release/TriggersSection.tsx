/** Triggers (M6-T5, HELP-3): webhooks (a secret address, an app's own signature, or AgentCanvas's) and cron schedules,
 * on the published version or the draft. The webhook and schedule forms are in WebhookTrigger.tsx and
 * ScheduleTrigger.tsx. */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiFetch } from "../api/client";
import type { DeploymentOut, TriggerCreated, TriggerOut } from "../api/generated";
import { useEditor } from "../editor/store";
import { confirmDialog } from "../ui/dialog";
import { describeCron } from "./cron";
import { TriggerNotify } from "./NotifySection";
import { ScheduleTimes, ScheduleTrigger } from "./ScheduleTrigger";
import { CreatedWebhook, NewWebhook, WebhookRow } from "./WebhookTrigger";

export function TriggersSection({ wfId }: { wfId: string }) {
  const qc = useQueryClient();
  const key = ["triggers", wfId];
  const triggers = useQuery({ queryKey: key, queryFn: () => apiFetch<TriggerOut[]>(`/workflows/${wfId}/triggers`) });
  const deps = useQuery({ queryKey: ["deployments", wfId], queryFn: () => apiFetch<DeploymentOut[]>(`/workflows/${wfId}/deployments`) });
  const published = deps.data?.find((d) => d.active);
  const open = useEditor((s) => s.wf); // the workflow in the editor: its input form asks for a schedule's input
  const [created, setCreated] = useState<TriggerCreated | null>(null);
  const [error, setError] = useState<string | null>(null);
  const create = async (kind: "webhook" | "cron", config: Record<string, unknown>, secret?: string): Promise<boolean> => {
    setError(null);
    try {
      const out = await apiFetch<TriggerCreated>(`/workflows/${wfId}/triggers`, {
        method: "POST", json: { kind, config, deployment_id: published?.id ?? null, ...(secret ? { secret } : {}) },
      });
      setCreated(out.kind === "webhook" ? out : null);
      void qc.invalidateQueries({ queryKey: key });
      void qc.invalidateQueries({ queryKey: ["live"] }); // the Live page's schedules and webhooks
      return true;
    } catch (e) {
      setError((e as Error).message);
      return false;
    }
  };
  // a failure is shown, not dropped (these were fire and forget)
  const act = async (call: () => Promise<unknown>) => {
    setError(null);
    try {
      await call();
      void qc.invalidateQueries({ queryKey: key });
      void qc.invalidateQueries({ queryKey: ["live"] });
    } catch (e) {
      setError((e as Error).message);
    }
  };
  const toggle = (t: TriggerOut) => act(() => apiFetch(`/triggers/${t.id}`, { method: "PATCH", json: { enabled: !t.enabled } }));
  const remove = async (t: TriggerOut) => {
    if (!await confirmDialog({
      title: `Delete this ${t.kind} trigger?`, body: `${t.kind === "webhook" ? "Calls to its address" : "Its schedule"} will no longer start runs.`,
      confirm: "Delete", danger: true,
    })) return;
    return act(() => apiFetch(`/triggers/${t.id}`, { method: "DELETE" }));
  };
  return (
    <section aria-label="triggers">
      <h4>Triggers <small className="muted">{published ? `run ${published.environment} v${published.semver}` : "run the draft"}</small></h4>
      {!published && (
        <p className="small warn-text" data-testid="trigger-draft-note">
          ⚠ Nothing is published: a trigger made now runs the draft, so every edit changes what it runs. Publish first
          to pin a version.
        </p>
      )}
      <NewWebhook onCreate={async (config, secret) => { await create("webhook", config, secret); }} />
      <ScheduleTrigger onCreate={(config) => create("cron", config)} wf={open?.id === wfId ? open : null} />
      {error && <p className="error-text small" role="alert">{error}</p>}
      {created && <CreatedWebhook t={created} />}
      <ul className="version-list">
        {(triggers.data ?? []).map((t) => (
          <li key={t.id} data-testid={`trigger-${t.kind}`}>
            <div className="row gap">
              <b>{t.kind === "cron" ? "schedule" : t.kind}</b> {t.kind === "cron"
                ? <><span className="small">{describeCron(String(t.config.schedule))}</span>{" "}
                  <code>{String(t.config.schedule)}</code> <span className="small muted">{String(t.config.timezone ?? "UTC")}</span></>
                : t.url && <code className="small">{t.url}</code>}
              {!t.enabled && <span className="badge warn">off</span>}
              <span className="spacer" />
              <button type="button" className="small" onClick={() => void toggle(t)}>{t.enabled ? "Disable" : "Enable"}</button>
              <button type="button" className="link small" aria-label={`delete trigger ${t.id}`} onClick={() => void remove(t)}>✕</button>
            </div>
            {t.kind === "cron" && <ScheduleTimes t={t} />}
            {t.kind === "webhook" && <WebhookRow t={t} act={act} onShown={setCreated} />}
            {!t.deployment_id && <p className="small warn-text">⚠ Runs the unpublished draft: every edit changes what it runs.</p>}
            {(t.warnings ?? []).map((w) => <p key={w} className="small warn-text" role="note">⚠ {w}</p>)}
            {t.kind === "cron" && t.last_error && (
              <p className="small error-text" role="status">
                ⚠ {(t.failures ?? 1) > 1 ? `The last ${t.failures} scheduled runs` : "The last scheduled run"} could not start: {t.last_error}
              </p>
            )}
            <TriggerNotify wfId={wfId} trigger={t} />
          </li>
        ))}
      </ul>
    </section>
  );
}
