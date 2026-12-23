/** A cron schedule (M6-T5, C-10): built from plain choices (every N minutes, daily at, weekdays at, weekly on…) or
 * written as cron, in an IANA time zone, saying what it means and when it runs next; and, for a schedule in the list,
 * when it runs next and how its last run went. */
import { useMemo, useState } from "react";
import type { TriggerOut } from "../api/generated";
import { DAYS, describeCron, type Every, formatRun, fromCron, MINUTE_STEPS, nextRuns, parseCron, toCron } from "./cron";

export function ScheduleTrigger({ onCreate }: { onCreate: (config: Record<string, unknown>) => Promise<void> }) {
  const [schedule, setSchedule] = useState("0 9 * * 1-5");
  const [timezone, setTimezone] = useState(localZone);
  const [custom, setCustom] = useState(false); // "Custom (cron)" picked: the builder stays out of the way
  const [input, setInput] = useState("{}");
  const [error, setError] = useState<string | null>(null);
  const spec = fromCron(schedule);
  const every: Every = custom ? "custom" : spec.every;
  const pick = (next: Partial<typeof spec>) => setSchedule(toCron({ ...spec, ...next }));
  const problem = useMemo(() => { const p = parseCron(schedule); return typeof p === "string" ? p : null; }, [schedule]);
  const upcoming = useMemo(() => nextRuns(schedule, timezone.trim() || "UTC", new Date()), [schedule, timezone]);
  const create = async () => {
    setError(null);
    let parsed: unknown;
    try {
      parsed = JSON.parse(input || "{}");
    } catch (e) {
      setError(`The input is not JSON: ${(e as Error).message}`);
      return;
    }
    await onCreate({ schedule, timezone: timezone.trim() || "UTC", input: parsed });
  };
  return (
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
        <button type="button" className="small" onClick={() => void create()}>+ Schedule</button>
        {error && <p className="error-text small" role="alert">{error}</p>}
      </fieldset>
  );
}

/** When a schedule runs next (off: when it would), and when it last ran and how that went. */
export function ScheduleTimes({ t }: { t: TriggerOut }) {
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
