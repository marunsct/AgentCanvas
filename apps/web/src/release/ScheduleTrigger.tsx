/** A cron schedule (M6-T5, C-10): built from plain choices (every N minutes, daily at, weekdays at, weekly on…) or
 * written as cron, in an IANA time zone, saying what it means and when it runs next; and, for a schedule in the list,
 * when it runs next and how its last run went. Each scheduled run's input is asked for with the workflow's input form
 * (HELP-10, run/InputForm.tsx), pre-filled with what was last tried in the Run tab; + Schedule waits until the
 * schedule, its time zone and its input can all be read. */
import { useMemo, useState } from "react";
import type { TriggerOut } from "../api/generated";
import { t, useT } from "../i18n";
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
    return t("schedule.badZone", { zone: z });
  }
}

export function ScheduleTrigger({ onCreate, wf }: {
  onCreate: (config: Record<string, unknown>) => Promise<boolean | void>; wf?: WF | null;
}) {
  const t = useT();
  const [schedule, setSchedule] = useState("0 9 * * 1-5");
  const [timezone, setTimezone] = useState(localZone);
  const [custom, setCustom] = useState(false); // "Custom (cron)" picked: the builder stays out of the way
  const [input, setInput] = useState("{}");
  const [json, setJson] = useState(false);
  const spec = fromCron(schedule);
  const every: Every = custom ? "custom" : spec.every;
  const pick = (next: Partial<typeof spec>) => setSchedule(toCron({ ...spec, ...next }));
  const parsed = parseCron(schedule);
  const wrong = typeof parsed === "string" ? parsed : null;
  const badZone = zoneProblem(timezone);
  const zone = badZone ? "UTC" : timezone.trim() || "UTC";
  const upcoming = useMemo(() => (wrong ? [] : nextRuns(schedule, zone, new Date())), [schedule, zone, wrong]);
  const never = !wrong && upcoming.length === 0; // 31 February: it can be read, and no day is one
  const form = useScheduleInput(wf ?? null, json, input, setInput);
  const problem = wrong ? t("schedule.problem", { why: wrong }) : never ? t("schedule.never") : null;
  const blocker = problem ?? badZone ?? form.problem;
  const create = async () => {
    if (blocker || form.input === null) return;
    const made = await onCreate({ schedule, timezone: timezone.trim() || "UTC", input: form.input });
    if (made !== false) toast(t("schedule.added", { schedule: describeCron(schedule), zone: timezone.trim() || "UTC" }));
  };
  return (
      <fieldset className="cron-builder">
        <legend className="small">{t("schedule.title")}</legend>
        <div className="row gap wrap">
          <select aria-label={t("schedule.howOften")} value={every} onChange={(e) => {
            const next = e.target.value as Every;
            setCustom(next === "custom");
            if (next !== "custom") pick({ every: next });
          }}>
            <option value="minutes">{t("schedule.every.minutes")}</option>
            <option value="hourly">{t("schedule.every.hourly")}</option>
            <option value="daily">{t("schedule.every.daily")}</option>
            <option value="weekdays">{t("schedule.every.weekdays")}</option>
            <option value="weekly">{t("schedule.every.weekly")}</option>
            <option value="custom">{t("schedule.every.custom")}</option>
          </select>
          {every === "minutes" && (
            <select aria-label={t("schedule.minutesLabel")} value={spec.n} onChange={(e) => pick({ n: Number(e.target.value) })}>
              {MINUTE_STEPS.map((n) => <option key={n} value={n}>{t("schedule.minutes", { n })}</option>)}
            </select>
          )}
          {every === "hourly" && (
            <label className="small row gap">{t("schedule.atMinute")}
              <input type="number" min={0} max={59} value={spec.minute} aria-label={t("schedule.atMinute")} style={{ width: "5em" }}
                onChange={(e) => pick({ minute: Math.min(59, Math.max(0, Number(e.target.value) || 0)) })} />
            </label>
          )}
          {every === "weekly" && (
            <select aria-label={t("schedule.dayLabel")} value={spec.day} onChange={(e) => pick({ day: Number(e.target.value) })}>
              {DAYS.map((d, i) => <option key={d} value={i}>{t("schedule.onDay", { day: t(d) })}</option>)}
            </select>
          )}
          {(every === "daily" || every === "weekdays" || every === "weekly") && (
            <label className="small row gap">{t("schedule.at")}
              <input type="time" value={spec.time} aria-label={t("schedule.atTime")} required onChange={(e) => e.target.value && pick({ time: e.target.value })} />
            </label>
          )}
          <input className="mono" value={schedule} onChange={(e) => setSchedule(e.target.value)} aria-label={t("schedule.cron")} size={14}
            title={t("schedule.cronHint")} />
          {/* the schedule is read in this zone, daylight saving included: 0 9 * * * is 09:00 there all year */}
          <input className="mono" value={timezone} onChange={(e) => setTimezone(e.target.value)} aria-label={t("schedule.zone")}
            list="cron-time-zones" title={t("schedule.zoneHint")} size={16}
            aria-invalid={Boolean(badZone) || undefined} />
          <datalist id="cron-time-zones">{zones().map((z) => <option key={z} value={z} />)}</datalist>
        </div>
        <p className="small muted" data-testid="cron-preview" aria-live="polite">
          {problem ? `${problem}.` : badZone ? `${badZone}.` : <>
            {t("schedule.means", { schedule: describeCron(schedule), zone })}
            {upcoming.length > 0 && <> {t("schedule.next", { times: upcoming.map((d) => formatRun(d, zone)).join(" · ") })}</>}
          </>}
        </p>
        <div className="schedule-input">
          <div className="row gap">
            <span className="small">{t("schedule.input")}</span>
            {wf && <InputModeToggle json={json} onChange={setJson} label={t("schedule.inputAs")} />}
          </div>
          {form.view}
        </div>
        <button type="button" className="small" onClick={() => void create()} disabled={Boolean(blocker)}
          title={blocker ?? undefined} data-testid="add-schedule">{t("schedule.add")}</button>
        {blocker && !problem && !badZone && <p className="error-text small" role="alert">{blocker}</p>}
      </fieldset>
  );
}

/** The scheduled runs' input: the workflow's input form (or its JSON) when the workflow is open in the editor, else
 * the input as JSON. */
function useScheduleInput(wf: WF | null, json: boolean, text: string, setText: (t: string) => void) {
  const t = useT();
  const form = useInputForm(wf ?? NO_WF, {
    json, id: "schedule", label: t("schedule.inputLabel"), empty: <p className="muted small">{t("input.none")}</p>,
  });
  if (wf) return form;
  let input: Record<string, unknown> | null = null;
  let problem: string | null = null;
  try {
    const v: unknown = JSON.parse(text || "{}");
    if (!v || typeof v !== "object" || Array.isArray(v)) throw new Error(t("schedule.mustBeObject", { example: "{…}" }));
    input = v as Record<string, unknown>;
  } catch (e) {
    problem = t("input.notJson", { why: (e as Error).message });
  }
  const view = (
    <label className="small">{t("schedule.asJson")}
      <input className="mono" value={text} onChange={(e) => setText(e.target.value)} aria-label={t("schedule.inputLabel")} />
    </label>
  );
  return { input, problem, view };
}

const NO_WF: WF = { id: "", name: "", nodes: [], edges: [], resources: [], state: { channels: [] } } as unknown as WF;

/** When a schedule runs next (off: when it would), and when it last ran and how that went. */
export function ScheduleTimes({ t: trigger }: { t: TriggerOut }) {
  const t = useT();
  const tz = String(trigger.config.timezone ?? "UTC");
  const next = trigger.next_runs ?? [];
  const status = trigger.last_run_status;
  const tone = status === "success" ? "ok" : status === "error" ? "err" : "";
  const times = next.map((d) => formatRun(d, tz)).join(" · ");
  return (
    <p className="small muted" data-testid="trigger-times">
      {next.length > 0 && <>{trigger.enabled ? t("schedule.next", { times }) : t("schedule.wouldRun", { times })} </>}
      {trigger.last_fired
        ? <>{t("schedule.lastRan", { when: formatRun(trigger.last_fired, tz) })}{status && <> · <span className={`badge ${tone}`}>{t("schedule.status", { status })}</span></>}</>
        : t("schedule.notRun")}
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
