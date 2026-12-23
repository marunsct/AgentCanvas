/** Results & alerts (HELP-2): send a workflow's results, and tell people when it fails, in plain words. A rule says
 * when (every result, a failure, N failures in a row, a schedule that cannot start, working again), where (e-mail,
 * Slack, Teams, a webhook) and for which runs (all unattended runs, one schedule or webhook, one environment). The
 * same form opens under each schedule and webhook as "Then send the result to…". */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiFetch } from "../api/client";
import type { DeploymentOut, NotifyRuleOut as RuleOut, NotifyRulesOut as RulesOut, NotifyTestOut as TestOut, TriggerOut } from "../api/generated";
import { useEditor } from "../editor/store";
import { confirmDialog, toast } from "../ui/dialog";
import { describeCron } from "./cron";

type Event = "success" | "failure" | "could_not_start" | "recovery";
type Channel = "email" | "slack" | "teams" | "webhook";
/** A rule as PUT takes it (the generated type spells its bounded lists as tuples). */
interface RuleIn {
  id?: string | null; events: Event[]; channel: Channel; to: string[]; url?: string | null;
  trigger_id?: string | null; deployment_id?: string | null; consecutive: number; fields: string[]; note: string; enabled: boolean;
}

export const WHEN: { id: Event; label: string }[] = [
  { id: "success", label: "Every result" },
  { id: "failure", label: "When it fails" },
  { id: "could_not_start", label: "When a schedule cannot start" },
  { id: "recovery", label: "When it works again" },
];
export const WHERE: { id: Channel; label: string; hint: string; placeholder: string }[] = [
  { id: "email", label: "E-mail", hint: "One or more addresses, separated by commas.", placeholder: "team@example.com" },
  { id: "slack", label: "Slack", hint: "In Slack: Apps › Incoming Webhooks › Add to a channel, then copy its address.",
    placeholder: "https://hooks.slack.com/services/…" },
  { id: "teams", label: "Microsoft Teams", hint: "In Teams: the channel's Workflows › “Post to a channel when a webhook request is received”, then copy its address.",
    placeholder: "https://…logic.azure.com/workflows/…" },
  { id: "webhook", label: "Webhook (for developers)", hint: "A signed JSON POST to your own address.",
    placeholder: "https://example.com/agentcanvas" },
];

const key = (wfId: string) => ["notify-rules", wfId];

/** What a rule does, as a sentence. */
export function describeRule(r: RuleOut, triggers: TriggerOut[] = [], deployments: DeploymentOut[] = []): string {
  const when = r.events.map((e) => {
    if (e === "failure" && r.consecutive > 1) return `after ${r.consecutive} failures in a row`;
    return ({ success: "every result", failure: "when it fails", could_not_start: "when a schedule cannot start",
      recovery: "when it works again" } as Record<string, string>)[e] ?? e;
  });
  const where = r.channel === "email" ? `by e-mail to ${r.to.join(", ")}` : `to ${WHERE.find((w) => w.id === r.channel)?.label ?? r.channel} (${r.target_hint})`;
  const t = triggers.find((x) => x.id === r.trigger_id);
  const d = deployments.find((x) => x.id === r.deployment_id);
  const runs = t ? ` — only for ${t.kind === "cron" ? `the schedule “${describeCron(String(t.config.schedule))}”` : "its webhook"}`
    : d ? ` — only for the published ${d.environment} version` : "";
  return `Send ${joinAnd(when)} ${where}${runs}.`;
}

function joinAnd(xs: string[]): string {
  return xs.length < 2 ? xs.join("") : `${xs.slice(0, -1).join(", ")} and ${xs[xs.length - 1]}`;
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
  const rules = useRules(wfId);
  const triggers = useQuery({ queryKey: ["triggers", wfId], queryFn: () => apiFetch<TriggerOut[]>(`/workflows/${wfId}/triggers`) });
  const deps = useQuery({ queryKey: ["deployments", wfId], queryFn: () => apiFetch<DeploymentOut[]>(`/workflows/${wfId}/deployments`) });
  const [adding, setAdding] = useState(false);
  const list = rules.data?.rules ?? [];
  return (
    <section aria-label="results and alerts">
      <h4>Results &amp; alerts</h4>
      <p className="muted small">
        Send the workflow's results to people, and tell them when it fails, for runs nobody is watching: its schedules,
        webhooks and published versions. Runs you start in the editor and tests are never sent.
      </p>
      {rules.isError && <p className="error-text small" role="alert">Could not load the rules: {(rules.error as Error).message}</p>}
      {!rules.isPending && !list.length && !adding && <p className="muted small" data-testid="notify-none">Nothing is sent yet.</p>}
      <RuleList wfId={wfId} rules={list} triggers={triggers.data ?? []} deployments={deps.data ?? []} />
      {adding
        ? <RuleForm wfId={wfId} rules={list} emailAvailable={Boolean(rules.data?.email_available)} triggers={triggers.data ?? []}
          deployments={(deps.data ?? []).filter((d) => d.active)} onDone={() => setAdding(false)} />
        : <button type="button" className="small" onClick={() => setAdding(true)}>+ Send results or alerts</button>}
    </section>
  );
}

/** "Then send the result to…" under one schedule or webhook. */
export function TriggerNotify({ wfId, trigger }: { wfId: string; trigger: TriggerOut }) {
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
        : <button type="button" className="link small" onClick={() => setOpen(true)}>Then send the result to…</button>}
    </div>
  );
}

function RuleList({ wfId, rules, all, triggers, deployments }: {
  wfId: string; rules: RuleOut[]; all?: RuleOut[]; triggers: TriggerOut[]; deployments?: DeploymentOut[];
}) {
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
    if (!await confirmDialog({ title: "Stop sending these messages?", body: describeRule(r, triggers, deployments), confirm: "Remove", danger: true })) return;
    await save(everything.filter((x) => x.id !== r.id).map(asInput));
  };
  const test = async (r: RuleOut) => {
    setError(null);
    try {
      const out = await apiFetch<TestOut>(`/workflows/${wfId}/notify-rules/test`, { method: "POST", json: { rule: asInput(r) } });
      if (out.ok) toast("Sent a test message"); else setError(`The test did not arrive: ${out.error}`);
    } catch (e) {
      setError((e as Error).message);
    }
  };
  if (!rules.length) return null;
  return (
    <>
      <ul className="version-list" aria-label="rules">
        {rules.map((r) => (
          <li key={r.id} data-testid="notify-rule">
            <div className="row gap">
              <span>{describeRule(r, triggers, deployments)}</span>
              {!r.enabled && <span className="badge warn">off</span>}
              {r.alerting && <span className="badge err" title="A failure message went out and no run has worked since">failing</span>}
              <span className="spacer" />
              <button type="button" className="link small" onClick={() => void test(r)}>Send a test</button>
              <button type="button" className="small" onClick={() => void toggle(r)}>{r.enabled ? "Pause" : "Resume"}</button>
              <button type="button" className="link small" aria-label="remove rule" onClick={() => void remove(r)}>✕</button>
            </div>
            {r.last && (
              <p className="muted small">
                Last message ({r.last.event.replace(/_/g, " ")}): {r.last.status === "delivered" ? "delivered" : r.last.status === "failed"
                  ? `could not be delivered — ${r.last.error}` : r.last.error ? `trying again — ${r.last.error}` : "on its way"}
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
      if (out.ok) toast("Sent a test message"); else setError(`The test did not arrive: ${out.error}`);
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
      if (made) setSecret(made); else { toast("Saved: messages will be sent from the next run"); onDone(); }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  if (secret) {
    return (
      <div className="callout" role="status" aria-label="webhook signing secret">
        <p><strong>Copy the signing secret now.</strong> It is not shown again. Each POST carries{" "}
          <code>X-AgentCanvas-Signature: sha256=…</code> over <code>&lt;X-AgentCanvas-Timestamp&gt;.&lt;body&gt;</code>.</p>
        <div className="row gap">
          <code className="mono" data-testid="notify-secret">{secret}</code>
          <button type="button" onClick={() => void navigator.clipboard?.writeText(secret).then(() => toast("Copied"))}>Copy</button>
          <button type="button" className="link small" onClick={onDone}>Done</button>
        </div>
      </div>
    );
  }
  return (
    <fieldset className="cron-builder" data-testid="notify-form">
      <legend className="small">Send results or alerts</legend>
      <div className="row gap wrap" role="group" aria-label="when">
        <span className="small">When:</span>
        {WHEN.filter((w) => w.id !== "could_not_start" || !fixedTrigger || triggers[0]?.kind === "cron").map((w) => (
          <label key={w.id} className="row small"><input type="checkbox" checked={events.includes(w.id)} onChange={() => flip(w.id)} />{w.label}</label>
        ))}
      </div>
      {events.includes("failure") && (
        <label className="small row gap">Tell me
          <select aria-label="failures in a row" value={consecutive} onChange={(e) => setConsecutive(Number(e.target.value))}>
            <option value={1}>after each failure</option>
            {[2, 3, 5, 10].map((n) => <option key={n} value={n}>after {n} failures in a row</option>)}
          </select>
          <span className="muted">(while it keeps failing, at most once an hour)</span>
        </label>
      )}
      <div className="row gap wrap">
        <label className="small row gap">Send to
          <select aria-label="send to" value={channel} onChange={(e) => { setChannel(e.target.value as Channel); setAddress(""); }}>
            {WHERE.map((w) => <option key={w.id} value={w.id} disabled={w.id === "email" && !emailAvailable}>{w.label}</option>)}
          </select>
        </label>
        <input aria-label={channel === "email" ? "e-mail addresses" : "address"} value={address} placeholder={where.placeholder}
          type={channel === "slack" || channel === "teams" ? "password" : "text"} autoComplete="off" size={34}
          onChange={(e) => setAddress(e.target.value)} />
      </div>
      <p className="muted small">{where.hint}{!emailAvailable && " E-mail needs the server's mail server (its operator sets AGENTCANVAS_SMTP_HOST)."}</p>
      {!fixedTrigger && (
        <label className="small row gap">For
          <select aria-label="which runs" value={scope} onChange={(e) => setScope(e.target.value)}>
            <option value="all">all its schedules, webhooks and published versions</option>
            {triggers.map((t) => <option key={t.id} value={`t:${t.id}`}>
              {t.kind === "cron" ? `the schedule “${describeCron(String(t.config.schedule))}”` : `the webhook ${t.id}`}</option>)}
            {deployments.map((d) => <option key={d.id} value={`d:${d.id}`}>the published {d.environment} version</option>)}
          </select>
        </label>
      )}
      {outputs.length > 0 && (events.includes("success") || events.includes("recovery")) && (
        <div className="row gap wrap" role="group" aria-label="include">
          <span className="small">Include:</span>
          <label className="row small"><input type="checkbox" checked={!fields.length} onChange={() => setFields([])} />every result field</label>
          {outputs.map((f) => (
            <label key={f} className="row small"><input type="checkbox" checked={fields.includes(f)}
              onChange={() => setFields(fields.includes(f) ? fields.filter((x) => x !== f) : [...fields, f])} />{f}</label>
          ))}
        </div>
      )}
      <label className="small">A line of your own at the top (optional)
        <input aria-label="note" value={note} maxLength={500} placeholder="e.g. Today's support summary" onChange={(e) => setNote(e.target.value)} />
      </label>
      <div className="row gap">
        <button type="button" className="primary small" disabled={!ready || busy} onClick={() => void save()}>Save</button>
        <button type="button" className="small" disabled={!ready} onClick={() => void test()}>Send a test</button>
        <button type="button" className="link small" onClick={onDone}>Cancel</button>
      </div>
      {error && <p className="error-text small" role="alert">{error}</p>}
    </fieldset>
  );
}
