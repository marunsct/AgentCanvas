/** Results & alerts (HELP-2): send a workflow's results, and tell people when it fails, in plain words. A rule says
 * when (every result, a failure, N failures in a row, a schedule that cannot start, working again), where (e-mail,
 * Slack, Teams, a webhook) and for which runs (all unattended runs, one schedule or webhook, one environment). The
 * same form opens under each schedule and webhook as "Then send the result to…". */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiFetch } from "../api/client";
import type { DeploymentOut, NotifyRuleOut as RuleOut, NotifyRulesOut as RulesOut, NotifyTestOut as TestOut, TriggerOut } from "../api/generated";
import { useEditor } from "../editor/store";
import { msg, rich, t, useT } from "../i18n";
import { confirmDialog, toast } from "../ui/dialog";
import { describeCron } from "./cron";

type Event = "success" | "failure" | "could_not_start" | "recovery";
type Channel = "email" | "slack" | "teams" | "webhook";
/** A rule as PUT takes it (the generated type spells its bounded lists as tuples). */
interface RuleIn {
  id?: string | null; events: Event[]; channel: Channel; to: string[]; url?: string | null;
  trigger_id?: string | null; deployment_id?: string | null; consecutive: number; fields: string[]; note: string; enabled: boolean;
}

// labels and hints are message keys
export const WHEN: { id: Event; label: string }[] = [
  { id: "success", label: msg("results.when.success") },
  { id: "failure", label: msg("results.when.failure") },
  { id: "could_not_start", label: msg("results.when.couldNotStart") },
  { id: "recovery", label: msg("results.when.recovery") },
];
export const WHERE: { id: Channel; label: string; hint: string; placeholder: string }[] = [
  { id: "email", label: msg("notify.channel.email"), hint: msg("results.where.emailHint"), placeholder: "team@example.com" },
  { id: "slack", label: msg("notify.channel.slack"), hint: msg("results.where.slackHint"),
    placeholder: "https://hooks.slack.com/services/…" },
  { id: "teams", label: msg("notify.channel.teams"), hint: msg("results.where.teamsHint"),
    placeholder: "https://…logic.azure.com/workflows/…" },
  { id: "webhook", label: msg("results.where.webhook"), hint: msg("results.where.webhookHint"),
    placeholder: "https://example.com/agentcanvas" },
];

const key = (wfId: string) => ["notify-rules", wfId];

/** What a rule does, as a sentence. */
export function describeRule(r: RuleOut, triggers: TriggerOut[] = [], deployments: DeploymentOut[] = []): string {
  const trigger = triggers.find((x) => x.id === r.trigger_id);
  const d = deployments.find((x) => x.id === r.deployment_id);
  return t("results.rule", {
    when: joinAnd(r.events.map((event) => t("results.rule.event", { event, n: r.consecutive }))),
    channel: r.channel, to: r.to.join(", "), app: t(WHERE.find((w) => w.id === r.channel)?.label ?? r.channel), hint: r.target_hint ?? "",
    runs: trigger ? (trigger.kind === "cron" ? "schedule" : "webhook") : d ? "published" : "all",
    schedule: trigger ? describeCron(String(trigger.config.schedule)) : "", environment: d?.environment ?? "",
  });
}

function joinAnd(xs: string[]): string {
  return xs.length < 2 ? xs.join("") : t("results.and", { list: xs.slice(0, -1).join(", "), last: xs[xs.length - 1] });
}

/** A saved rule as the API takes it back (its address stays: no url sent). */
function asInput(r: RuleOut): RuleIn {
  return {
    id: r.id, events: r.events as Event[], channel: r.channel as Channel, to: r.to, trigger_id: r.trigger_id,
    deployment_id: r.deployment_id, consecutive: r.consecutive, fields: r.fields, note: r.note, enabled: r.enabled,
  };
}

function useRules(wfId: string) {
  return useQuery({ queryKey: key(wfId), queryFn: () => apiFetch<RulesOut>(`/workflows/${wfId}/notify-rules`) });
}

/** The Publish drawer's "Results & alerts" tab. */
export function NotifySection({ wfId }: { wfId: string }) {
  const t = useT();
  const rules = useRules(wfId);
  const triggers = useQuery({ queryKey: ["triggers", wfId], queryFn: () => apiFetch<TriggerOut[]>(`/workflows/${wfId}/triggers`) });
  const deps = useQuery({ queryKey: ["deployments", wfId], queryFn: () => apiFetch<DeploymentOut[]>(`/workflows/${wfId}/deployments`) });
  const [adding, setAdding] = useState(false);
  const list = rules.data?.rules ?? [];
  return (
    <section aria-label={t("results.label")}>
      <h4>{t("results.title")}</h4>
      <p className="muted small">
        {t("results.intro")}
      </p>
      {rules.isError && <p className="error-text small" role="alert">{t("results.loadFailed", { why: (rules.error as Error).message })}</p>}
      {!rules.isPending && !list.length && !adding && <p className="muted small" data-testid="notify-none">{t("results.none")}</p>}
      <RuleList wfId={wfId} rules={list} triggers={triggers.data ?? []} deployments={deps.data ?? []} />
      {adding
        ? <RuleForm wfId={wfId} rules={list} emailAvailable={Boolean(rules.data?.email_available)} triggers={triggers.data ?? []}
          deployments={(deps.data ?? []).filter((d) => d.active)} onDone={() => setAdding(false)} />
        : <button type="button" className="small" onClick={() => setAdding(true)}>{t("results.add")}</button>}
    </section>
  );
}

/** "Then send the result to…" under one schedule or webhook. */
export function TriggerNotify({ wfId, trigger }: { wfId: string; trigger: TriggerOut }) {
  const t = useT();
  const rules = useRules(wfId);
  const [open, setOpen] = useState(false);
  const list = Array.isArray(rules.data?.rules) ? rules.data.rules : [];
  const mine = list.filter((r) => r.trigger_id === trigger.id);
  return (
    <div className="small" data-testid={`trigger-notify-${trigger.id}`}>
      {mine.length > 0 && <RuleList wfId={wfId} rules={mine} all={list} triggers={[trigger]} />}
      {open
        ? <RuleForm wfId={wfId} rules={list} emailAvailable={Boolean(rules.data?.email_available)} triggers={[trigger]}
          deployments={[]} fixedTrigger={trigger.id} onDone={() => setOpen(false)} />
        : <button type="button" className="link small" onClick={() => setOpen(true)}>{t("results.then")}</button>}
    </div>
  );
}

function RuleList({ wfId, rules, all, triggers, deployments }: {
  wfId: string; rules: RuleOut[]; all?: RuleOut[]; triggers: TriggerOut[]; deployments?: DeploymentOut[];
}) {
  const t = useT();
  const qc = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const everything = all ?? rules;
  const save = async (next: RuleIn[]) => {
    setError(null);
    try {
      qc.setQueryData(key(wfId), await apiFetch<RulesOut>(`/workflows/${wfId}/notify-rules`, { method: "PUT", json: { rules: next } }));
    } catch (e) {
      setError((e as Error).message);
    }
  };
  const toggle = (r: RuleOut) => save(everything.map((x) => ({ ...asInput(x), enabled: x.id === r.id ? !x.enabled : x.enabled })));
  const remove = async (r: RuleOut) => {
    if (!await confirmDialog({ title: t("results.removeTitle"), body: describeRule(r, triggers, deployments), confirm: t("common.remove"), danger: true })) return;
    await save(everything.filter((x) => x.id !== r.id).map(asInput));
  };
  const test = async (r: RuleOut) => {
    setError(null);
    try {
      const out = await apiFetch<TestOut>(`/workflows/${wfId}/notify-rules/test`, { method: "POST", json: { rule: asInput(r) } });
      if (out.ok) toast(t("results.testSent")); else setError(t("results.testFailed", { why: String(out.error) }));
    } catch (e) {
      setError((e as Error).message);
    }
  };
  if (!rules.length) return null;
  return (
    <>
      <ul className="version-list" aria-label={t("results.rules")}>
        {rules.map((r) => (
          <li key={r.id} data-testid="notify-rule">
            <div className="row gap">
              <span>{describeRule(r, triggers, deployments)}</span>
              {!r.enabled && <span className="badge warn">{t("results.off")}</span>}
              {r.alerting && <span className="badge err" title={t("results.failingHint")}>{t("results.failing")}</span>}
              <span className="spacer" />
              <button type="button" className="link small" onClick={() => void test(r)}>{t("notify.test")}</button>
              <button type="button" className="small" onClick={() => void toggle(r)}>{r.enabled ? t("results.pause") : t("results.resume")}</button>
              <button type="button" className="link small" aria-label={t("results.removeLabel")} onClick={() => void remove(r)}>✕</button>
            </div>
            {r.last && (
              <p className="muted small">
                {t("results.last", {
                  kind: r.last.event, event: r.last.event.replace(/_/g, " "),
                  outcome: r.last.status === "delivered" ? t("results.last.delivered")
                    : r.last.status === "failed" ? t("results.last.failed", { why: String(r.last.error) })
                      : r.last.error ? t("results.last.retrying", { why: r.last.error }) : t("results.last.sending"),
                })}
              </p>
            )}
          </li>
        ))}
      </ul>
      {error && <p className="error-text small" role="alert">{error}</p>}
    </>
  );
}

function RuleForm({ wfId, rules, emailAvailable, triggers, deployments, fixedTrigger, onDone }: {
  wfId: string; rules: RuleOut[]; emailAvailable: boolean; triggers: TriggerOut[]; deployments: DeploymentOut[];
  fixedTrigger?: string; onDone: () => void;
}) {
  const t = useT();
  const qc = useQueryClient();
  const wf = useEditor((s) => s.wf);
  const outputs = (wf?.state.channels ?? []).filter((c) => (c.io ?? "inout") !== "in").map((c) => c.name);
  const [events, setEvents] = useState<Event[]>(fixedTrigger ? ["success", "failure"] : ["failure"]);
  const [consecutive, setConsecutive] = useState(1);
  const [channel, setChannel] = useState<Channel>(emailAvailable ? "email" : "slack");
  const [address, setAddress] = useState("");
  const [scope, setScope] = useState(fixedTrigger ? `t:${fixedTrigger}` : "all");
  const [fields, setFields] = useState<string[]>([]);
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [secret, setSecret] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const where = WHERE.find((w) => w.id === channel)!;
  const rule = (): RuleIn => ({
    events, channel, consecutive, note, fields, enabled: true,
    to: channel === "email" ? address.split(/[\s,;]+/).filter(Boolean) : [],
    url: channel === "email" ? null : address.trim(),
    trigger_id: scope.startsWith("t:") ? scope.slice(2) : null,
    deployment_id: scope.startsWith("d:") ? scope.slice(2) : null,
  });
  const ready = events.length > 0 && address.trim().length > 0;
  const flip = (e: Event) => setEvents(events.includes(e) ? events.filter((x) => x !== e) : [...events, e]);
  const test = async () => {
    setError(null);
    try {
      const out = await apiFetch<TestOut>(`/workflows/${wfId}/notify-rules/test`, { method: "POST", json: { rule: rule() } });
      if (out.ok) toast(t("results.testSent")); else setError(t("results.testFailed", { why: String(out.error) }));
    } catch (e) {
      setError((e as Error).message);
    }
  };
  const save = async () => {
    setError(null);
    setBusy(true);
    try {
      const out = await apiFetch<RulesOut>(`/workflows/${wfId}/notify-rules`, {
        method: "PUT", json: { rules: [...rules.map(asInput), rule()] },
      });
      qc.setQueryData(key(wfId), out);
      const made = Object.values(out.secrets ?? {})[0];
      if (made) setSecret(made); else { toast(t("results.saved")); onDone(); }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  if (secret) {
    return (
      <div className="callout" role="status" aria-label={t("notify.webhook.secretLabel")}>
        <p>{rich("results.secret", {
          copy: <strong>{t("notify.webhook.copyStrong")}</strong>,
          header: <code>X-AgentCanvas-Signature: sha256=…</code>, // i18n-ignore: a header
          signed: <code>&lt;X-AgentCanvas-Timestamp&gt;.&lt;body&gt;</code>, // i18n-ignore: what is signed
        })}</p>
        <div className="row gap">
          <code className="mono" data-testid="notify-secret">{secret}</code>
          <button type="button" onClick={() => void navigator.clipboard?.writeText(secret).then(() => toast(t("results.copied")))}>{t("common.copy")}</button>
          <button type="button" className="link small" onClick={onDone}>{t("notify.webhook.done")}</button>
        </div>
      </div>
    );
  }
  return (
    <fieldset className="cron-builder" data-testid="notify-form">
      <legend className="small">{t("results.form")}</legend>
      <div className="row gap wrap" role="group" aria-label={t("results.whenLabel")}>
        <span className="small">{t("results.whenTitle")}</span>
        {WHEN.filter((w) => w.id !== "could_not_start" || !fixedTrigger || triggers[0]?.kind === "cron").map((w) => (
          <label key={w.id} className="row small"><input type="checkbox" checked={events.includes(w.id)} onChange={() => flip(w.id)} />{t(w.label)}</label>
        ))}
      </div>
      {events.includes("failure") && (
        <label className="small row gap">{t("results.tellMe")}
          <select aria-label={t("results.inARow")} value={consecutive} onChange={(e) => setConsecutive(Number(e.target.value))}>
            <option value={1}>{t("results.afterEach")}</option>
            {[2, 3, 5, 10].map((n) => <option key={n} value={n}>{t("results.afterN", { n })}</option>)}
          </select>
          <span className="muted">{t("results.hourly")}</span>
        </label>
      )}
      <div className="row gap wrap">
        <label className="small row gap">{t("results.sendTo")}
          <select aria-label={t("results.sendToLabel")} value={channel} onChange={(e) => { setChannel(e.target.value as Channel); setAddress(""); }}>
            {WHERE.map((w) => <option key={w.id} value={w.id} disabled={w.id === "email" && !emailAvailable}>{t(w.label)}</option>)}
          </select>
        </label>
        <input aria-label={channel === "email" ? t("notify.email.toLabel") : t("results.address")} value={address} placeholder={where.placeholder}
          type={channel === "slack" || channel === "teams" ? "password" : "text"} autoComplete="off" size={34}
          onChange={(e) => setAddress(e.target.value)} />
      </div>
      <p className="muted small">{t(where.hint)}{!emailAvailable && ` ${t("results.noMailServer", { setting: "AGENTCANVAS_SMTP_HOST" })}`}</p>
      {!fixedTrigger && (
        <label className="small row gap">{t("results.for")}
          <select aria-label={t("results.which")} value={scope} onChange={(e) => setScope(e.target.value)}>
            <option value="all">{t("results.for.all")}</option>
            {triggers.map((x) => <option key={x.id} value={`t:${x.id}`}>
              {x.kind === "cron" ? t("results.for.schedule", { schedule: describeCron(String(x.config.schedule)) }) : t("results.for.webhook", { id: x.id })}</option>)}
            {deployments.map((d) => <option key={d.id} value={`d:${d.id}`}>{t("results.for.published", { environment: d.environment })}</option>)}
          </select>
        </label>
      )}
      {outputs.length > 0 && (events.includes("success") || events.includes("recovery")) && (
        <div className="row gap wrap" role="group" aria-label={t("results.includeLabel")}>
          <span className="small">{t("results.include")}</span>
          <label className="row small"><input type="checkbox" checked={!fields.length} onChange={() => setFields([])} />{t("results.everyField")}</label>
          {outputs.map((f) => (
            <label key={f} className="row small"><input type="checkbox" checked={fields.includes(f)}
              onChange={() => setFields(fields.includes(f) ? fields.filter((x) => x !== f) : [...fields, f])} />{f}</label>
          ))}
        </div>
      )}
      <label className="small">{t("results.note")}
        <input aria-label={t("results.noteLabel")} value={note} maxLength={500} placeholder={t("results.notePlaceholder")} onChange={(e) => setNote(e.target.value)} />
      </label>
      <div className="row gap">
        <button type="button" className="primary small" disabled={!ready || busy} onClick={() => void save()}>{t("common.save")}</button>
        <button type="button" className="small" disabled={!ready} onClick={() => void test()}>{t("notify.test")}</button>
        <button type="button" className="link small" onClick={onDone}>{t("common.cancel")}</button>
      </div>
      {error && <p className="error-text small" role="alert">{error}</p>}
    </fieldset>
  );
}
