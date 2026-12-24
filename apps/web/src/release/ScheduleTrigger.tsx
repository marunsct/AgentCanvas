/** A cron schedule (M6-T5, C-10): built from plain choices (every N minutes, daily at, weekdays at, weekly on…) or
 * written as cron, in an IANA time zone, saying what it means and when it runs next; and, for a schedule in the list,
 * when it runs next and how its last run went. Each scheduled run's input is asked for with the workflow's input form
 * (HELP-10, run/InputForm.tsx), pre-filled with what was last tried in the Run tab; + Schedule waits until the
 * schedule, its time zone and its input can all be read. */
import { useMemo, useState } from "react";
import type { TriggerOut } from "../api/generated";
import type { WF } from "../ir/model";
import { InputModeToggle, useInputForm } from "../run/InputForm";
import { toast } from "../ui/dialog";
import { DAYS, describeCron, type Every, formatRun, fromCron, MINUTE_STEPS, nextRuns, parseCron, toCron } from "./cron";

/** Why `zone` is not a time zone the browser knows (null: it is). Pure. */
export function zoneProblem(zone: string): string | null {
  const z = zone.trim();
  if (!z) return null; // empty means UTC
  try {
    new Intl.DateTimeFormat("en", { timeZone: z });
    return null;
  } catch {
    return `“${z}” is not a time zone: type a name such as Europe/Berlin, America/New_York or UTC`;
  }
}

export function ScheduleTrigger({ onCreate, wf }: {
  onCreate: (config: Record<string, unknown>) => Promise<boolean | void>; wf?: WF | null;
}) {
  const [schedule, setSchedule] = useState("0 9 * * 1-5");
  const [timezone, setTimezone] = useState(localZone);
  const [custom, setCustom] = useState(false); // "Custom (cron)" picked: the builder stays out of the way
  const [input, setInput] = useState("{}");
  const [json, setJson] = useState(false);
  const spec = fromCron(schedule);
  const every: Every = custom ? "custom" : spec.every;
  const pick = (next: Partial<typeof spec>) => setSchedule(toCron({ ...spec, ...next }));
  const problem = useMemo(() => { const p = parseCron(schedule); return typeof p === "string" ? p : null; }, [schedule]);
  const badZone = zoneProblem(timezone);
  const zone = badZone ? "UTC" : timezone.trim() || "UTC";
  const upcoming = useMemo(() => (problem ? [] : nextRuns(schedule, zone, new Date())), [schedule, zone, problem]);
  const form = useScheduleInput(wf ?? null, json, input, setInput);
  const blocker = problem ? `Not a schedule yet: ${problem}` : badZone ?? form.problem;
  const create = async () => {
    if (blocker || form.input === null) return;
    const made = await onCreate({ schedule, timezone: timezone.trim() || "UTC", input: form.input });
    if (made !== false) toast(`Schedule added: ${describeCron(schedule)}, ${timezone.trim() || "UTC"} time`);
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
            list="cron-time-zones" title="IANA time zone the schedule runs in, e.g. Europe/Berlin or UTC" size={16}
            aria-invalid={Boolean(badZone) || undefined} />
          <datalist id="cron-time-zones">{zones().map((z) => <option key={z} value={z} />)}</datalist>
        </div>
        <p className="small muted" data-testid="cron-preview" aria-live="polite">
          {problem ? `Not a schedule yet: ${problem}.` : badZone ? `${badZone}.` : <>
            {describeCron(schedule)}, {zone} time.
            {upcoming.length > 0 && <> Next: {upcoming.map((d) => formatRun(d, zone)).join(" · ")}.</>}
          </>}
        </p>
        <div className="schedule-input">
          <div className="row gap">
            <span className="small">Input for each scheduled run</span>
            {wf && <InputModeToggle json={json} onChange={setJson} label="schedule input as" />}
          </div>
          {form.view}
        </div>
        <button type="button" className="small" onClick={() => void create()} disabled={Boolean(blocker)}
          title={blocker ?? undefined} data-testid="add-schedule">+ Schedule</button>
        {blocker && !problem && !badZone && <p className="error-text small" role="alert">{blocker}</p>}
      </fieldset>
  );
}

/** The scheduled runs' input: the workflow's input form (or its JSON) when the workflow is open in the editor, else
 * the input as JSON. */
function useScheduleInput(wf: WF | null, json: boolean, text: string, setText: (t: string) => void) {
  const form = useInputForm(wf ?? NO_WF, { json, id: "schedule", label: "cron input", empty: <p className="muted small">This workflow takes no input.</p> });
  if (wf) return form;
  let input: Record<string, unknown> | null = null;
  let problem: string | null = null;
  try {
    const v: unknown = JSON.parse(text || "{}");
    if (!v || typeof v !== "object" || Array.isArray(v)) throw new Error("it must be an object, {…}");
    input = v as Record<string, unknown>;
  } catch (e) {
    problem = `The input is not JSON: ${(e as Error).message}`;
  }
  const view = (
    <label className="small">As JSON
      <input className="mono" value={text} onChange={(e) => setText(e.target.value)} aria-label="cron input" />
    </label>
  );
  return { input, problem, view };
}

const NO_WF: WF = { id: "", name: "", nodes: [], edges: [], resources: [], state: { channels: [] } } as unknown as WF;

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
