/** Triggers (M6-T5, HELP-3, HELP-4, COMP-5): webhooks (a secret address, an app's own signature, or AgentCanvas's),
 * cron schedules, e-mail (a mailbox, or a mail service that posts it), public forms and app events (a new item in a
 * connected app), on the published version or the draft. Their forms are in WebhookTrigger.tsx, ScheduleTrigger.tsx,
 * EmailTrigger.tsx, FormTrigger.tsx and AppTrigger.tsx. */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiFetch } from "../api/client";
import type { ConnectorSummary, DeploymentOut, TriggerCreated, TriggerOut, TriggerRuleOut } from "../api/generated";
import { useEditor } from "../editor/store";
import { rich, useT } from "../i18n";
import { useBusinessConnectors } from "../settings/businessConnectors";
import { confirmDialog } from "../ui/dialog";
import { ShownOnce } from "../ui/ShownOnce";
import { AppRow, NewAppTrigger } from "./AppTrigger";
import { describeCron } from "./cron";
import { EmailRow, NewEmailTrigger, SOURCES, type Source } from "./EmailTrigger";
import { FormRow, formLink, NewFormTrigger } from "./FormTrigger";
import { InstantMark } from "./InstantTrigger";
import { TriggerNotify } from "./NotifySection";
import { ScheduleTimes, ScheduleTrigger } from "./ScheduleTrigger";
import { CreatedWebhook, NewWebhook, WebhookRow } from "./WebhookTrigger";

type Kind = "webhook" | "cron" | "email" | "form" | "app";

/** The app's and its event's own names, for a webhook that stands for an app trigger. */
function namesOf(t: TriggerOut, apps: ConnectorSummary[] | undefined): { app?: string; event?: string } {
  const source = t.config.source as { connector?: string; trigger?: string } | null | undefined;
  const app = source && apps?.find((c) => c.id === source.connector);
  if (!app) return {};
  return { app: app.title, event: (app.triggers as unknown as { name: string; title: string }[]).find((x) => x.name === source?.trigger)?.title };
}

export function TriggersSection({ wfId }: { wfId: string }) {
  const tr = useT();
  const qc = useQueryClient();
  const key = ["triggers", wfId];
  const triggers = useQuery({ queryKey: key, queryFn: () => apiFetch<TriggerOut[]>(`/workflows/${wfId}/triggers`) });
  const deps = useQuery({ queryKey: ["deployments", wfId], queryFn: () => apiFetch<DeploymentOut[]>(`/workflows/${wfId}/deployments`) });
  // whether a trigger may run the draft here, and the environments one can run (N1: release rules, the organisation)
  const rule = useQuery({ queryKey: ["trigger-rule", wfId], queryFn: () => apiFetch<TriggerRuleOut>(`/workflows/${wfId}/trigger-rule`) });
  const served = rule.data?.environments ?? [];
  const [picked, setPicked] = useState<string | null>(null); // the environment a new trigger runs; null: prod, or the first
  const active = (deps.data ?? []).filter((d) => d.active);
  const published = active.find((d) => d.environment === picked) ?? active.find((d) => d.environment === "prod") ?? active[0];
  const gone = (t: TriggerOut) => (deps.data ?? []).some((d) => d.id === t.deployment_id && !d.active); // unpublished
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
      void qc.invalidateQueries({ queryKey: ["go-live", wfId] });
      void qc.invalidateQueries({ queryKey: ["draft-triggers"] });
    } catch (e) {
      setError((e as Error).message);
    }
  };
  const bind = (id: string, environment: string) => act(() => apiFetch(`/triggers/${id}`, { method: "PATCH", json: { environment } }));
  const toggle = (t: TriggerOut) => act(() => apiFetch(`/triggers/${t.id}`, { method: "PATCH", json: { enabled: !t.enabled } }));
  const remove = async (t: TriggerOut) => {
    if (!await confirmDialog({
      title: tr("triggers.deleteTitle", { kind: t.kind }), body: tr("triggers.deleteBody", { kind: t.kind }),
      confirm: tr("triggers.delete"), danger: true,
    })) return;
    return act(() => apiFetch(`/triggers/${t.id}`, { method: "DELETE" }));
  };
  return (
    <section aria-label={tr("triggers.label")}>
      <h4>{tr("triggers.title")} <small className="muted">{published
        ? tr("triggers.runPublished", { environment: published.environment, version: published.semver }) : tr("triggers.runDraft")}</small></h4>
      {!published && (
        <p className="small warn-text" data-testid="trigger-draft-note">
          ⚠ {rule.data?.needs_environment
            ? tr("triggers.needsEnvironment", { why: rule.data.why ?? "" })
            : tr("triggers.nothingPublished")}
        </p>
      )}
      {active.length > 1 && (
        <label className="row gap small">
          {tr("triggers.runs")}
          <select value={published?.environment} data-testid="trigger-environment" onChange={(e) => setPicked(e.target.value)}>
            {/* i18n-ignore: an environment and its version */}
            {active.map((d) => <option key={d.id} value={d.environment}>{d.environment} v{d.semver}</option>)}
          </select>
        </label>
      )}
      <NewWebhook onCreate={async (config, secret) => { await create("webhook", config, secret); }} />
      <ScheduleTrigger onCreate={(config) => create("cron", config)} wf={editing} />
      <NewEmailTrigger onCreate={(config, secret) => create("email", config, secret)} wf={editing} />
      <NewFormTrigger onCreate={(config) => create("form", config)} wf={editing} />
      <NewAppTrigger onCreate={(config, kind) => create(kind ?? "app", config)} wf={editing} />
      {error && <p className="error-text small" role="alert">{error}</p>}
      {created && created.kind === "form" && created.form_url && (
        <ShownOnce again value={formLink(created.form_url)} label={tr("formTrigger.link")} testId="form-created">{tr("triggers.formMade")}</ShownOnce>
      )}
      {created && created.kind !== "form" && (created.secret || created.secret_url || created.kind === "webhook") && <CreatedWebhook t={created} />}
      <ul className="version-list">
        {(triggers.data ?? []).map((t) => (
          <li key={t.id} data-testid={`trigger-${t.kind}`}>
            <div className="row gap">
              <b>{tr("triggers.kind", { kind: t.kind })}</b> {t.kind === "cron"
                ? <><span className="small">{describeCron(String(t.config.schedule))}</span>{" "}
                  <code>{String(t.config.schedule)}</code> <span className="small muted">{String(t.config.timezone ?? "UTC")}</span></>
                : t.kind === "email" && <span className="small muted">{tr(SOURCES[String(t.config.source) as Source] ?? "")}</span>}
              {!t.enabled && <span className="badge warn">{tr("triggers.off")}</span>}
              <span className="spacer" />
              <button type="button" className="small" onClick={() => void toggle(t)}>{t.enabled ? tr("triggers.disable") : tr("triggers.enable")}</button>
              <button type="button" className="link small" aria-label={tr("triggers.deleteLabel", { id: t.id })} onClick={() => void remove(t)}>✕</button>
            </div>
            {t.kind === "cron" && <ScheduleTimes t={t} />}
            {t.kind === "webhook" && <InstantMark trigger={t} {...namesOf(t, apps.data?.connectors)} />}
            {t.kind === "webhook" && <WebhookRow t={t} act={act} onShown={setCreated} />}
            {t.kind === "email" && <EmailRow t={t} act={act} onShown={setCreated} wf={editing} />}
            {t.kind === "form" && <FormRow t={t} act={act} onShown={setCreated} wf={editing} />}
            {t.kind === "app" && <AppRow t={t} act={act} wf={editing} apps={apps.data?.connectors} />}
            {t.deployment_id
              ? gone(t)
                ? <p className="small warn-text" role="status" data-testid={`trigger-gone-${t.id}`}>⚠ {tr("triggers.unpublished", { environment: t.environment ?? "" })}</p>
                : t.environment && <p className="small muted">{rich("triggers.runsEnvironment", { environment: <b>{t.environment}</b> })}</p>
              : <DraftBound trigger={t} rule={rule.data} served={served} onBind={(env) => bind(t.id, env)} />}
            {(t.warnings ?? []).map((w) => <p key={w} className="small warn-text" role="note">⚠ {w}</p>)}
            {t.kind === "cron" && t.last_error && (
              <p className="small error-text" role="status">
                {tr("triggers.notStarted", { n: Math.max(1, t.failures ?? 1), why: t.last_error })}
              </p>
            )}
            {t.kind === "app" && t.last_error && (
              <p className={`small ${(t.failures ?? 0) > 0 ? "error-text" : "muted"}`} role="status">
                {!t.enabled && t.last_error.startsWith("switched off") ? tr("triggers.appOff", { why: t.last_error.replace(/^switched off:?\s*/, "") })
                  : (t.failures ?? 0) > 0 ? tr("triggers.appFailed", { why: t.last_error }) : tr("triggers.appSkipped", { why: t.last_error })}
              </p>
            )}
            {t.kind === "email" && t.last_error && !listed(t) && (
              <p className={`small ${(t.failures ?? 0) > 0 ? "error-text" : "muted"}`} role="status">
                {(t.failures ?? 0) > 0 ? tr("triggers.mailFailed", { why: t.last_error }) : tr("triggers.mailSkipped", { why: t.last_error })}
              </p>
            )}
            <TriggerNotify wfId={wfId} trigger={t} />
          </li>
        ))}
      </ul>
    </section>
  );
}

/** Whether an e-mail trigger's last word is about a mail it lists as not run (EmailRow), so it is not said twice. */
function listed(t: TriggerOut): boolean {
  const last = t.skipped_mail?.[0];
  return !!last && !!t.last_error && t.last_error.replace(/^not run: /, "").startsWith(last.detail);
}

/** A trigger that names no environment (N1): that it runs the draft, past the release rules when there are some, and a
 * button for each environment it can run instead. */
function DraftBound({ trigger, rule, served, onBind }: {
  trigger: TriggerOut; rule?: TriggerRuleOut; served: TriggerRuleOut["environments"]; onBind: (environment: string) => Promise<void>;
}) {
  const t = useT();
  const stopped = rule?.draft_triggers === "never";
  return (
    <div className="small warn-text" data-testid="trigger-on-draft">
      {t("triggers.onDraft")}
      {stopped ? ` ${t("triggers.draftStopped")}` : rule?.needs_environment && ` ${t("triggers.draftPastRules", { why: rule.why ?? "" })}`}
      {served.length > 0
        ? served.map((e) => (
          <button key={e.environment} type="button" className="small" data-testid={`bind-${trigger.id}-${e.environment}`}
            onClick={() => void onBind(e.environment)}>{t("triggers.bind", { environment: e.environment, version: e.semver })}</button>
        ))
        : rule?.needs_environment && ` ${t("triggers.publishFirst")}`}
    </div>
  );
}
