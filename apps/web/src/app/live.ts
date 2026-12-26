/** What is live in the project (GET /projects/{id}/live): the workflow list's status columns and the Live page. */
import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import { PROJECT_ID } from "../api/queries";
import type { WorkflowLiveOut } from "../api/generated";
import { msg, t } from "../i18n";
import { formatDateTime } from "../i18n/format";
import type { Tone } from "../ui/Badge";

export type WorkflowLive = WorkflowLiveOut;
export type LiveDeployment = WorkflowLive["deployments"][number];
export type LiveTrigger = WorkflowLive["triggers"][number];

export function useLive() {
  return useQuery({
    queryKey: ["live", PROJECT_ID],
    queryFn: () => apiFetch<WorkflowLive[]>(`/projects/${PROJECT_ID}/live`),
    staleTime: 15_000,
  });
}

/** A workflow's publishing state in a few words: "Draft", "Live 1.2.0", "Live 1.2.0 · edited", "Switched off". */
export function publishState(w: Pick<WorkflowLive, "deployments"> | undefined): { label: string; tone: Tone; title: string } {
  const deps = w?.deployments ?? [];
  if (!deps.length) return { label: t("live.draft"), tone: "neutral", title: t("live.draftTitle") };
  const on = deps.filter((d) => d.active);
  if (!on.length) return { label: t("live.switchedOff"), tone: "warn", title: t("live.switchedOffTitle") };
  const main = on.find((d) => d.environment === "prod") ?? on[0];
  const env = main.environment === "prod" ? "" : ` (${main.environment})`;
  const more = on.length > 1 ? ` +${on.length - 1}` : "";
  const version = `${main.semver}${env}${more}`;
  return main.draft_changed
    ? { label: t("live.edited", { version }), tone: "ok", title: t("live.editedTitle", { version: main.semver }) }
    : { label: t("live.live", { version }), tone: "ok", title: t("live.liveTitle", { version: main.semver }) };
}

const RUN_TONES: Record<string, Tone> = { success: "ok", error: "err", interrupted: "warn", running: "running", cancelled: "neutral" };
const RUN_LABELS: Record<string, string> = {
  success: msg("live.run.success"), error: msg("live.run.error"), interrupted: msg("live.run.interrupted"),
  running: msg("live.run.running"), cancelled: msg("live.run.cancelled"),
};

/** A run status as a word and a colour ("Failed", err). */
export function runState(status: string): { label: string; tone: Tone } {
  return { label: RUN_LABELS[status] ? t(RUN_LABELS[status]) : status, tone: RUN_TONES[status] ?? "neutral" };
}

const TRIGGER_NAMES: Record<LiveTrigger["kind"], string> = {
  cron: msg("live.trigger.cron"), webhook: msg("live.trigger.webhook"), form: msg("live.trigger.form"),
  email: msg("live.trigger.email"), app: msg("live.trigger.app"),
};

/** What starts a workflow, by kind. */
export const triggerName = (kind: LiveTrigger["kind"]) => t(TRIGGER_NAMES[kind]);

/** The badges a workflow's triggers make: one per kind, "Schedule", "Webhook", "Form"…, noting when all are off. */
export function triggerBadges(triggers: LiveTrigger[] | undefined): { kind: string; label: string; on: boolean; title: string }[] {
  const out = [];
  for (const kind of Object.keys(TRIGGER_NAMES) as LiveTrigger["kind"][]) {
    const of = (triggers ?? []).filter((x) => x.kind === kind);
    if (!of.length) continue;
    const on = of.some((x) => x.enabled);
    const label = triggerName(kind);
    const next = of.filter((x) => x.next_run).map((x) => x.next_run!).sort()[0];
    out.push({
      kind, on, label: of.length > 1 ? `${label} ×${of.length}` : label,
      title: !on ? t("live.trigger.off", { label }) : next ? t("live.trigger.next", { label, when: formatDateTime(next) }) : t("live.trigger.on", { label }),
    });
  }
  return out;
}

/** "in 5 min", "in 3 hours", "in 2 days": how soon, for a schedule's next run. */
export function until(when: string, now: number = Date.now()): string {
  const s = Math.round((new Date(when).getTime() - now) / 1000);
  if (Number.isNaN(s)) return "";
  if (s < 60) return "within a minute";
  const m = Math.round(s / 60);
  if (m < 60) return `in ${m} min`;
  const h = Math.round(m / 60);
  if (h < 24) return `in ${h} hour${h > 1 ? "s" : ""}`;
  const d = Math.round(h / 24);
  return `in ${d} day${d > 1 ? "s" : ""}`;
}

/** The workflows with something live: a deployment or a trigger. */
export const withSomethingLive = (all: WorkflowLive[]) => all.filter((w) => w.deployments.length || w.triggers.length);
