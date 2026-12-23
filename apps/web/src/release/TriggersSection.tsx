/** Triggers (M6-T5): signed webhooks and cron schedules, on the published version or the draft. A schedule is built
 * from plain choices (every N minutes, daily at, weekdays at, weekly on…) or written as cron, and says what it means
 * and when it runs next. */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { API_BASE, apiFetch } from "../api/client";
import type { DeploymentOut, TriggerCreated, TriggerOut } from "../api/generated";
import { confirmDialog } from "../ui/dialog";
import { TriggerNotify } from "./NotifySection";
import { DAYS, describeCron, type Every, formatRun, fromCron, MINUTE_STEPS, nextRuns, parseCron, toCron } from "./cron";

export function TriggersSection({ wfId }: { wfId: string }) {
  const qc = useQueryClient();
  const key = ["triggers", wfId];
  const triggers = useQuery({ queryKey: key, queryFn: () => apiFetch<TriggerOut[]>(`/workflows/${wfId}/triggers`) });
  const deps = useQuery({ queryKey: ["deployments", wfId], queryFn: () => apiFetch<DeploymentOut[]>(`/workflows/${wfId}/deployments`) });
  const published = deps.data?.find((d) => d.active);
  const [schedule, setSchedule] = useState("0 9 * * 1-5");
  const [timezone, setTimezone] = useState(localZone);
  const [custom, setCustom] = useState(false); // "Custom (cron)" picked: the builder stays out of the way
  const [input, setInput] = useState("{}");
  const [created, setCreated] = useState<TriggerCreated | null>(null);
  const [error, setError] = useState<string | null>(null);
  const create = async (kind: "webhook" | "cron") => {
    setError(null);
    try {
      const config = kind === "cron" ? { schedule, timezone: timezone.trim() || "UTC", input: JSON.parse(input || "{}") } : {};
      const out = await apiFetch<TriggerCreated>(`/workflows/${wfId}/triggers`, {
        method: "POST", json: { kind, config, deployment_id: published?.id ?? null },
      });
      setCreated(out.kind === "webhook" ? out : null);
      void qc.invalidateQueries({ queryKey: key });
    } catch (e) {
      setError((e as Error).message);
    }
  };
  // a failure is shown, not dropped (these were fire and forget)
  const act = async (call: () => Promise<unknown>) => {
    setError(null);
    try {
      await call();
      void qc.invalidateQueries({ queryKey: key });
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
  const spec = fromCron(schedule);
  const every: Every = custom ? "custom" : spec.every;
  const pick = (next: Partial<typeof spec>) => setSchedule(toCron({ ...spec, ...next }));
  const problem = useMemo(() => { const p = parseCron(schedule); return typeof p === "string" ? p : null; }, [schedule]);
  const upcoming = useMemo(() => nextRuns(schedule, timezone.trim() || "UTC", new Date()), [schedule, timezone]);
  return (
    <section aria-label="triggers">
      <h4>Triggers <small className="muted">{published ? `run ${published.environment} v${published.semver}` : "run the draft"}</small></h4>
      {!published && (
        <p className="small warn-text" data-testid="trigger-draft-note">
          ⚠ Nothing is published: a trigger made now runs the draft, so every edit changes what it runs. Publish first
          to pin a version.
        </p>
      )}
      <div className="row gap">
        <button type="button" className="small" onClick={() => void create("webhook")}>+ Webhook</button>
        <span className="muted small">a URL other apps call to start a run</span>
      </div>
      <fieldset className="cron-builder">
        <legend className="small">Schedule</legend>
        <div className="row gap wrap">
          <select aria-label="how often" value={every} onChange={(e) => {
            const next = e.target.value as Every;
            setCustom(next === "custom");
            if (next !== "custom") pick({ every: next });
          }}>
            <option value="minutes">Every few minutes</option>
            <option value="hourly">Every hour</option>
            <option value="daily">Every day</option>
            <option value="weekdays">Every weekday</option>
            <option value="weekly">Every week</option>
            <option value="custom">Custom (cron)</option>
          </select>
          {every === "minutes" && (
            <select aria-label="every how many minutes" value={spec.n} onChange={(e) => pick({ n: Number(e.target.value) })}>
              {MINUTE_STEPS.map((n) => <option key={n} value={n}>{n === 1 ? "every minute" : `every ${n} minutes`}</option>)}
            </select>
          )}
          {every === "hourly" && (
            <label className="small row gap">at minute
              <input type="number" min={0} max={59} value={spec.minute} aria-label="at minute" style={{ width: "5em" }}
                onChange={(e) => pick({ minute: Math.min(59, Math.max(0, Number(e.target.value) || 0)) })} />
            </label>
          )}
          {every === "weekly" && (
            <select aria-label="day of the week" value={spec.day} onChange={(e) => pick({ day: Number(e.target.value) })}>
              {DAYS.map((d, i) => <option key={d} value={i}>on {d}</option>)}
            </select>
          )}
          {(every === "daily" || every === "weekdays" || every === "weekly") && (
            <label className="small row gap">at
              <input type="time" value={spec.time} aria-label="at time" required onChange={(e) => e.target.value && pick({ time: e.target.value })} />
            </label>
          )}
          <input className="mono" value={schedule} onChange={(e) => setSchedule(e.target.value)} aria-label="cron schedule" size={14}
            title="Minute hour day-of-month month weekday (MON-FRI, JAN…), or @hourly, @daily, @weekly, @monthly" />
          {/* the schedule is read in this zone, daylight saving included: 0 9 * * * is 09:00 there all year */}
          <input className="mono" value={timezone} onChange={(e) => setTimezone(e.target.value)} aria-label="cron time zone"
            list="cron-time-zones" title="IANA time zone the schedule runs in, e.g. Europe/Berlin or UTC" size={16} />
          <datalist id="cron-time-zones">{zones().map((z) => <option key={z} value={z} />)}</datalist>
        </div>
        <p className="small muted" data-testid="cron-preview" aria-live="polite">
          {problem ? `Not a schedule yet: ${problem}.` : <>
            {describeCron(schedule)}, {timezone.trim() || "UTC"} time.
            {upcoming.length > 0 && <> Next: {upcoming.map((d) => formatRun(d, timezone.trim() || "UTC")).join(" · ")}.</>}
          </>}
        </p>
        <label className="small">Input for each scheduled run (JSON)
          <input className="mono" value={input} onChange={(e) => setInput(e.target.value)} aria-label="cron input" />
        </label>
        <button type="button" className="small" onClick={() => void create("cron")}>+ Schedule</button>
      </fieldset>
      {error && <p className="error-text small" role="alert">{error}</p>}
      {created && (
        <div className="key-box small" data-testid="webhook-secret">
          POST <code>{location.origin}{API_BASE}{created.url?.replace(/^\/v1/, "")}</code> with headers{" "}
          <code>X-AgentCanvas-Timestamp: &lt;unix seconds&gt;</code> and{" "}
          <code>X-AgentCanvas-Signature: sha256=HMAC(timestamp + "." + body)</code> (refused after 5 minutes) — signing
          secret (shown once): <code>{created.secret}</code>
        </div>
      )}
      <ul className="version-list">
        {(triggers.data ?? []).map((t) => (
          <li key={t.id} data-testid={`trigger-${t.kind}`}>
            <div className="row gap">
              <b>{t.kind === "cron" ? "schedule" : t.kind}</b> {t.kind === "cron"
                ? <><span className="small">{describeCron(String(t.config.schedule))}</span>{" "}
                  <code>{String(t.config.schedule)}</code> <span className="small muted">{String(t.config.timezone ?? "UTC")}</span></>
                : <code className="small">{t.url}</code>}
              {!t.enabled && <span className="badge warn">off</span>}
              <span className="spacer" />
              <button type="button" className="small" onClick={() => void toggle(t)}>{t.enabled ? "Disable" : "Enable"}</button>
              <button type="button" className="link small" aria-label={`delete trigger ${t.id}`} onClick={() => void remove(t)}>✕</button>
            </div>
            {t.kind === "cron" && <ScheduleTimes t={t} />}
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

/** When a schedule runs next (off: when it would), and when it last ran and how that went. */
function ScheduleTimes({ t }: { t: TriggerOut }) {
  const tz = String(t.config.timezone ?? "UTC");
  const next = t.next_runs ?? [];
  const tone = t.last_run_status === "success" ? "ok" : t.last_run_status === "error" ? "err" : "";
  return (
    <p className="small muted" data-testid="trigger-times">
      {next.length > 0 && <>{t.enabled ? "Next" : "Off; would run"}: {next.map((d) => formatRun(d, tz)).join(" · ")}. </>}
      {t.last_fired
        ? <>Last ran {formatRun(t.last_fired, tz)}{t.last_run_status && <> · <span className={`badge ${tone}`}>{t.last_run_status}</span></>}</>
        : "Has not run yet."}
    </p>
  );
}

function localZone(): string {
  return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
}

function zones(): string[] {
  try {
    return ["UTC", ...Intl.supportedValuesOf("timeZone").filter((z) => z !== "UTC")];
  } catch {
    return ["UTC"]; // an older browser: any IANA name can still be typed
  }
}
