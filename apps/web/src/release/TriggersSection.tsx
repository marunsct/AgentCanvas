/** Triggers (M6-T5, HELP-3, HELP-4, COMP-5): webhooks (a secret address, an app's own signature, or AgentCanvas's),
 * cron schedules, e-mail (a mailbox, or a mail service that posts it), public forms and app events (a new item in a
 * connected app), on the published version or the draft. Their forms are in WebhookTrigger.tsx, ScheduleTrigger.tsx,
 * EmailTrigger.tsx, FormTrigger.tsx and AppTrigger.tsx. */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiFetch } from "../api/client";
import type { ConnectorSummary, DeploymentOut, TriggerCreated, TriggerOut } from "../api/generated";
import { useEditor } from "../editor/store";
import { useBusinessConnectors } from "../settings/businessConnectors";
import { confirmDialog } from "../ui/dialog";
import { AppRow, NewAppTrigger } from "./AppTrigger";
import { describeCron } from "./cron";
import { EmailRow, NewEmailTrigger, SOURCES, type Source } from "./EmailTrigger";
import { FormRow, NewFormTrigger } from "./FormTrigger";
import { InstantMark } from "./InstantTrigger";
import { TriggerNotify } from "./NotifySection";
import { ScheduleTimes, ScheduleTrigger } from "./ScheduleTrigger";
import { CreatedWebhook, NewWebhook, WebhookRow } from "./WebhookTrigger";

type Kind = "webhook" | "cron" | "email" | "form" | "app";
const NAMES: Record<string, string> = { cron: "schedule", webhook: "webhook", email: "e-mail", form: "form", app: "app event" };
const GONE: Record<string, string> = {
  webhook: "Calls to its address", cron: "Its schedule", email: "E-mail that arrives", form: "Its page (the link)",
  app: "New items in the app",
};

/** The app's and its event's own names, for a webhook that stands for an app trigger. */
function namesOf(t: TriggerOut, apps: ConnectorSummary[] | undefined): { app?: string; event?: string } {
  const source = t.config.source as { connector?: string; trigger?: string } | null | undefined;
  const app = source && apps?.find((c) => c.id === source.connector);
  if (!app) return {};
  return { app: app.title, event: (app.triggers as unknown as { name: string; title: string }[]).find((x) => x.name === source?.trigger)?.title };
}

export function TriggersSection({ wfId }: { wfId: string }) {
  const qc = useQueryClient();
  const key = ["triggers", wfId];
  const triggers = useQuery({ queryKey: key, queryFn: () => apiFetch<TriggerOut[]>(`/workflows/${wfId}/triggers`) });
  const deps = useQuery({ queryKey: ["deployments", wfId], queryFn: () => apiFetch<DeploymentOut[]>(`/workflows/${wfId}/deployments`) });
  const published = deps.data?.find((d) => d.active);
  const open = useEditor((s) => s.wf); // the workflow in the editor: its input form asks for a schedule's input
  const editing = open?.id === wfId ? open : null;
  const apps = useBusinessConnectors();
  const [created, setCreated] = useState<TriggerCreated | null>(null);
  const [error, setError] = useState<string | null>(null);
  const create = async (kind: Kind, config: Record<string, unknown>, secret?: string): Promise<boolean> => {
    setError(null);
    try {
      const out = await apiFetch<TriggerCreated>(`/workflows/${wfId}/triggers`, {
        method: "POST", json: { kind, config, deployment_id: published?.id ?? null, ...(secret ? { secret } : {}) },
      });
      setCreated(out.kind === "cron" || out.kind === "app" ? null : out);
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
      title: `Delete this ${NAMES[t.kind] ?? t.kind} trigger?`, body: `${GONE[t.kind] ?? "It"} will no longer start runs.`,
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
      <ScheduleTrigger onCreate={(config) => create("cron", config)} wf={editing} />
      <NewEmailTrigger onCreate={(config, secret) => create("email", config, secret)} wf={editing} />
      <NewFormTrigger onCreate={(config) => create("form", config)} wf={editing} />
      <NewAppTrigger onCreate={(config, kind) => create(kind ?? "app", config)} wf={editing} />
      {error && <p className="error-text small" role="alert">{error}</p>}
      {created && created.kind === "form" && created.form_url && (
        <div className="key-box small" data-testid="form-created">Form made: share this link — <code>{location.origin}{created.form_url}</code></div>
      )}
      {created && created.kind !== "form" && (created.secret || created.secret_url || created.kind === "webhook") && <CreatedWebhook t={created} />}
      <ul className="version-list">
        {(triggers.data ?? []).map((t) => (
          <li key={t.id} data-testid={`trigger-${t.kind}`}>
            <div className="row gap">
              <b>{NAMES[t.kind] ?? t.kind}</b> {t.kind === "cron"
                ? <><span className="small">{describeCron(String(t.config.schedule))}</span>{" "}
                  <code>{String(t.config.schedule)}</code> <span className="small muted">{String(t.config.timezone ?? "UTC")}</span></>
                : t.kind === "email" ? <span className="small muted">{SOURCES[String(t.config.source) as Source] ?? ""}</span>
                : t.kind === "webhook" && t.url && <code className="small">{t.url}</code>}
              {!t.enabled && <span className="badge warn">off</span>}
              <span className="spacer" />
              <button type="button" className="small" onClick={() => void toggle(t)}>{t.enabled ? "Disable" : "Enable"}</button>
              <button type="button" className="link small" aria-label={`delete trigger ${t.id}`} onClick={() => void remove(t)}>✕</button>
            </div>
            {t.kind === "cron" && <ScheduleTimes t={t} />}
            {t.kind === "webhook" && <InstantMark trigger={t} {...namesOf(t, apps.data?.connectors)} />}
            {t.kind === "webhook" && <WebhookRow t={t} act={act} onShown={setCreated} />}
            {t.kind === "email" && <EmailRow t={t} act={act} onShown={setCreated} wf={editing} />}
            {t.kind === "form" && <FormRow t={t} act={act} onShown={setCreated} wf={editing} />}
            {t.kind === "app" && <AppRow t={t} act={act} wf={editing} apps={apps.data?.connectors} />}
            {!t.deployment_id && <p className="small warn-text">⚠ Runs the unpublished draft: every edit changes what it runs.</p>}
            {(t.warnings ?? []).map((w) => <p key={w} className="small warn-text" role="note">⚠ {w}</p>)}
            {t.kind === "cron" && t.last_error && (
              <p className="small error-text" role="status">
                ⚠ {(t.failures ?? 1) > 1 ? `The last ${t.failures} scheduled runs` : "The last scheduled run"} could not start: {t.last_error}
              </p>
            )}
            {t.kind === "app" && t.last_error && (
              <p className={`small ${(t.failures ?? 0) > 0 ? "error-text" : "muted"}`} role="status">
                {!t.enabled && t.last_error.startsWith("switched off") ? "⚠ This trigger was " : (t.failures ?? 0) > 0 ? "⚠ The app could not be read or a run could not start: " : "Last item not run: "}{t.last_error}
              </p>
            )}
            {t.kind === "email" && t.last_error && (
              <p className={`small ${(t.failures ?? 0) > 0 ? "error-text" : "muted"}`} role="status">
                {(t.failures ?? 0) > 0 ? "⚠ The mailbox could not be read: " : "Last e-mail not run: "}{t.last_error}
              </p>
            )}
            <TriggerNotify wfId={wfId} trigger={t} />
          </li>
        ))}
      </ul>
    </section>
  );
}
