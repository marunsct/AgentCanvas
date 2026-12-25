/** Instant app triggers (FIX-12): where an app signs its webhooks in a way AgentCanvas can check, an app trigger can be
 * "Instant (webhook)" instead of read every minute. It is made as a webhook trigger that stands for the app trigger
 * (`config.source`): the same event and the same fields. A person pastes its address at the app; nothing is
 * registered there for them, so the steps are shown here. */
import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import type { PresetOut, PushTriggerOut, TriggerOut } from "../api/generated";
import { rich, useT } from "../i18n";

export type How = "poll" | "push";
export interface Instant { push: PushTriggerOut; preset: PresetOut | undefined }

/** How this app's event can be instant; null when it can only be read every minute. */
export function useInstant(connector: string | undefined, trigger: string | undefined): Instant | null {
  const pushes = useQuery({ queryKey: ["webhook-push-triggers"], queryFn: () => apiFetch<PushTriggerOut[]>("/webhook-push-triggers"), staleTime: Infinity });
  const presets = useQuery({ queryKey: ["webhook-presets"], queryFn: () => apiFetch<PresetOut[]>("/webhook-presets"), staleTime: Infinity });
  const push = Array.isArray(pushes.data) ? pushes.data.find((p) => p.connector === connector && p.trigger === trigger) : undefined;
  if (!push) return null;
  return { push, preset: Array.isArray(presets.data) ? presets.data.find((p) => p.id === push.preset) : undefined };
}

/** The webhook trigger's config that stands for this app trigger. Pure. */
export function instantConfig(
  { push }: Instant, params: Record<string, unknown>, mapping: Record<string, string> | null,
): Record<string, unknown> {
  return { auth: "preset", preset: push.preset, source: { connector: push.connector, trigger: push.trigger, params }, input_mapping: mapping };
}

export function HowOften({ how, onChange }: { how: How; onChange: (how: How) => void }) {
  const t = useT();
  return (
    <div className="row gap wrap small" role="radiogroup" aria-label={t("instant.how")}>
      <label className="row gap">
        <input type="radio" name="app-trigger-how" checked={how === "poll"} onChange={() => onChange("poll")} />{t("instant.poll")}
      </label>
      <label className="row gap">
        <input type="radio" name="app-trigger-how" checked={how === "push"} onChange={() => onChange("push")} />{t("instant.push")}
      </label>
    </div>
  );
}

/** What to do at the app, before and after the trigger is made. */
export function InstantSteps({ instant: { push, preset }, app }: { instant: Instant; app: string }) {
  const t = useT();
  const theirs = preset?.secret === "vendor";
  return (
    <div className="small muted" data-testid="instant-steps">
      <p>{t("instant.about", { app })}</p>
      <ol>
        <li>{theirs ? t("instant.make") : t("instant.makeSecret")}</li>
        <li>{rich("instant.events", { app, events: <b>{push.events.join(", ")}</b> })}{preset?.setup ? ` ${preset.setup}` : ""}</li>
        {theirs && <li>{t("instant.secret", { app, secret: preset?.secret_label ?? "" })}</li>}
      </ol>
      {preset?.docs && <p><a href={preset.docs} target="_blank" rel="noreferrer">{t("instant.docs", { app })}</a></p>}
    </div>
  );
}

/** On a webhook trigger that stands for an app trigger: which event it is for, and what to send to its address. */
export function InstantMark({ trigger, app, event }: { trigger: TriggerOut; app?: string; event?: string }) {
  const t = useT();
  const source = trigger.config.source as { connector?: string; trigger?: string; params?: Record<string, unknown> } | null | undefined;
  const instant = useInstant(source?.connector, source?.trigger);
  if (!source) return null;
  const params = Object.entries(source.params ?? {}).map(([k, v]) => `${k} ${String(v)}`).join(", ");
  const name = app ?? source.connector ?? "";
  return (
    <p className="small" data-testid="instant-mark">
      {rich("instant.mark", { event: <b>{event ?? source.trigger}</b>, app: <b>{name}</b> })}{params ? ` · ${params}` : ""}
      {instant && <span className="muted"> {t("instant.markEvents", { app: name, events: instant.push.events.join(", ") })}</span>}
    </p>
  );
}
