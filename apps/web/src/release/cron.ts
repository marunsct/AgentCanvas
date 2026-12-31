/** Cron schedules for people: a builder's choices (every N minutes, hourly, daily, weekdays, weekly) to and from a
 * 5-field expression, a sentence that says what an expression means, and the next times it runs in a time zone (a
 * preview while one is written; the API's `next_runs` is the word on a saved trigger). Reads expressions as the
 * server does (services/triggers.py `Cron`). */
import { msg, t } from "../i18n";
import { formatLocale } from "../i18n/format";

export type Every = "minutes" | "hourly" | "daily" | "weekdays" | "weekly" | "custom";

export interface CronSpec {
  every: Every;
  n: number; // minutes: every n minutes
  minute: number; // hourly: at this minute
  time: string; // daily, weekdays, weekly: "HH:MM"
  day: number; // weekly: 0 Sunday … 6 Saturday
}

export const MINUTE_STEPS = [1, 2, 5, 10, 15, 30];
/** The days of the week, Sunday first (message keys). */
export const DAYS = [
  msg("cron.day.0"), msg("cron.day.1"), msg("cron.day.2"), msg("cron.day.3"), msg("cron.day.4"), msg("cron.day.5"), msg("cron.day.6"),
];
const MACROS: Record<string, string> = {
  "@yearly": "0 0 1 1 *", "@annually": "0 0 1 1 *", "@monthly": "0 0 1 * *", "@weekly": "0 0 * * 0",
  "@daily": "0 0 * * *", "@midnight": "0 0 * * *", "@hourly": "0 * * * *",
};
const DEFAULTS: CronSpec = { every: "weekdays", n: 5, minute: 0, time: "09:00", day: 1 };

const pad = (x: number) => String(x).padStart(2, "0");
const clock = (h: number, m: number) => `${pad(h)}:${pad(m)}`;

/** The expression for a builder's choices (a custom one is written by hand, so it has none). */
export function toCron(s: CronSpec): string {
  const [h, m] = s.time.split(":").map(Number);
  switch (s.every) {
    case "minutes": return s.n <= 1 ? "* * * * *" : `*/${s.n} * * * *`;
    case "hourly": return `${s.minute} * * * *`;
    case "daily": return `${m} ${h} * * *`;
    case "weekdays": return `${m} ${h} * * 1-5`;
    case "weekly": return `${m} ${h} * * ${s.day}`;
    default: return "";
  }
}

/** The builder's choices that make `expr`, or `every: "custom"` when the builder cannot (the rest keep defaults). */
export function fromCron(expr: string): CronSpec {
  const e = MACROS[expr.trim().toLowerCase()] ?? expr.trim();
  const f = e.split(/\s+/);
  const custom = { ...DEFAULTS, every: "custom" as const };
  if (f.length !== 5) return custom;
  const [mi, ho, dom, mon, dow] = f;
  const num = (x: string, hi: number) => (/^\d+$/.test(x) && Number(x) <= hi ? Number(x) : null);
  if (dom !== "*" || mon !== "*") return custom;
  if (ho === "*" && dow === "*") {
    if (mi === "*") return { ...DEFAULTS, every: "minutes", n: 1 };
    const step = /^\*\/(\d+)$/.exec(mi);
    if (step && MINUTE_STEPS.includes(Number(step[1]))) return { ...DEFAULTS, every: "minutes", n: Number(step[1]) };
    const m = num(mi, 59);
    return m === null ? custom : { ...DEFAULTS, every: "hourly", minute: m };
  }
  const m = num(mi, 59), h = num(ho, 23);
  if (m === null || h === null) return custom;
  const time = clock(h, m);
  if (dow === "*") return { ...DEFAULTS, every: "daily", time };
  if (dow === "1-5" || dow.toUpperCase() === "MON-FRI") return { ...DEFAULTS, every: "weekdays", time };
  const d = /^[0-7]$/.test(dow) ? Number(dow) % 7 : ["SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT"].indexOf(dow.toUpperCase());
  return d < 0 ? custom : { ...DEFAULTS, every: "weekly", day: d, time };
}

/** What `expr` means, in a sentence ("Every weekday (Monday to Friday) at 09:00"); a schedule the builder cannot
 * make reads "Custom schedule". */
export function describeCron(expr: string): string {
  const s = fromCron(expr);
  const at = s.time;
  switch (s.every) {
    case "minutes": return t("cron.minutes", { n: s.n });
    case "hourly": return s.minute === 0 ? t("cron.hourly") : t("cron.hourlyAt", { minute: pad(s.minute) });
    case "daily": return t("cron.daily", { time: at });
    case "weekdays": return t("cron.weekdays", { time: at });
    case "weekly": return t("cron.weekly", { day: t(DAYS[s.day]), time: at });
    default: return MACROS[expr.trim().toLowerCase()] ? t("cron.customNamed", { schedule: expr.trim() }) : t("cron.custom");
  }
}

// ------------------------------------------------------------------------------------- reading a schedule ----
const RANGES: [number, number][] = [[0, 59], [0, 23], [1, 31], [1, 12], [0, 7]];
const NAMES: Record<string, number>[] = [
  {}, {}, {},
  Object.fromEntries("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split(" ").map((m, i) => [m, i + 1])),
  Object.fromEntries("SUN MON TUE WED THU FRI SAT".split(" ").map((d, i) => [d, i])),
];

interface Fields { sets: Set<number>[]; domAny: boolean; dowAny: boolean }

/** The fields of `expr`, or why it is not a schedule. */
export function parseCron(expr: string): Fields | string {
  const e = expr.trim().startsWith("@") ? MACROS[expr.trim().toLowerCase()] : expr.trim();
  if (!e) return t("cron.wrong.empty");
  const parts = e.split(/\s+/);
  if (parts.length !== 5) return t("cron.wrong.fields");
  const sets: Set<number>[] = [];
  for (let i = 0; i < 5; i++) {
    const [lo, hi] = RANGES[i];
    const set = new Set<number>();
    for (const part of parts[i].split(",")) {
      const [rng, stepS, ...more] = part.split("/");
      const step = stepS === undefined ? 1 : /^\d+$/.test(stepS) && !more.length ? Number(stepS) : NaN;
      const num = (x: string) => (x.toUpperCase() in NAMES[i] ? NAMES[i][x.toUpperCase()] : /^\d+$/.test(x) ? Number(x) : NaN);
      let a: number, b: number;
      if (rng === "*") [a, b] = [lo, hi];
      else if (rng.includes("-")) [a, b] = /^[^-]+-[^-]+$/.test(rng) ? (rng.split("-").map(num) as [number, number]) : [NaN, NaN];
      else { a = num(rng); b = stepS === undefined ? a : hi; }
      if (i === 4 && b === 0 && a > 0) b = 7; // FRI-SUN: Sunday, 0 and 7, ends the week here
      if (!Number.isInteger(step) || step < 1 || !(lo <= a && a <= b && b <= hi)) return t("cron.wrong.value", { value: part, lo, hi });
      for (let x = a; x <= b; x += step) set.add(i === 4 ? x % 7 : x);
    }
    sets.push(set);
  }
  return { sets, domAny: parts[2] === "*", dowAny: parts[4] === "*" };
}

const formatters = new Map<string, Intl.DateTimeFormat>();
function localParts(t: number, tz: string) {
  let f = formatters.get(tz);
  if (!f) {
    f = new Intl.DateTimeFormat("en-US", {
      timeZone: tz, hourCycle: "h23", year: "numeric", month: "numeric", day: "numeric", hour: "numeric", minute: "numeric", weekday: "short",
    });
    formatters.set(tz, f);
  }
  const p = Object.fromEntries(f.formatToParts(new Date(t)).map((x) => [x.type, x.value]));
  return {
    month: Number(p.month), day: Number(p.day), hour: Number(p.hour) % 24, minute: Number(p.minute),
    weekday: ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"].indexOf(p.weekday),
  };
}

/** How far ahead the next runs are looked for: past three 29 Februaries, and short enough that a schedule that never
 * runs ("0 0 31 2 *") does not hold up the page at every key press. */
const HORIZON_MS = 21 * 366 * 86_400_000;

/** The next `n` times after `from` that `expr` runs in the time zone `tz`; none for a schedule or zone that cannot be
 * read. A preview: around a daylight-saving change it may differ from the server's by that hour. */
export function nextRuns(expr: string, tz: string, from: Date, n = 3): Date[] {
  const fields = parseCron(expr);
  if (typeof fields === "string") return [];
  const [minute, hour, dom, month, dow] = fields.sets;
  const out: Date[] = [];
  let t = Math.floor(from.getTime() / 60_000) * 60_000 + 60_000;
  try {
    for (const until = t + HORIZON_MS; t < until && out.length < n;) {
      const p = localParts(t, tz);
      const dayOk = fields.domAny || fields.dowAny ? dom.has(p.day) && dow.has(p.weekday) : dom.has(p.day) || dow.has(p.weekday);
      if (!month.has(p.month) || !dayOk) {
        const toMidnight = (24 - p.hour) * 60 - p.minute;
        t += Math.max(1, toMidnight > 60 ? toMidnight - 60 : toMidnight) * 60_000; // an hour short: a day may be 23 h
      } else if (!hour.has(p.hour)) {
        t += (60 - p.minute) * 60_000;
      } else {
        if (minute.has(p.minute)) out.push(new Date(t));
        t += 60_000;
      }
    }
  } catch {
    return []; // not a time zone
  }
  return out;
}

/** A run time as people read it in the schedule's time zone, e.g. "Mon 28 Dec, 09:00". */
export function formatRun(when: Date | string, tz: string): string {
  try {
    return new Intl.DateTimeFormat(formatLocale(), {
      timeZone: tz, weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
    }).format(new Date(when));
  } catch {
    return new Date(when).toISOString().slice(0, 16).replace("T", " ") + " UTC";
  }
}
