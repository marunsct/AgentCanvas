import { describe, expect, it } from "vitest";
import { describeCron, fromCron, nextRuns, parseCron, toCron } from "./cron";

describe("the schedule builder", () => {
  it("makes the expression for each choice and reads it back", () => {
    const base = { n: 5, minute: 0, time: "09:00", day: 1 };
    const cases = [
      [{ ...base, every: "minutes", n: 15 }, "*/15 * * * *"],
      [{ ...base, every: "minutes", n: 1 }, "* * * * *"],
      [{ ...base, every: "hourly", minute: 30 }, "30 * * * *"],
      [{ ...base, every: "daily", time: "07:45" }, "45 7 * * *"],
      [{ ...base, every: "weekdays", time: "09:00" }, "0 9 * * 1-5"],
      [{ ...base, every: "weekly", day: 0, time: "18:30" }, "30 18 * * 0"],
    ] as const;
    for (const [spec, expr] of cases) {
      expect(toCron(spec)).toBe(expr);
      expect(fromCron(expr)).toMatchObject(spec);
    }
  });

  it("calls anything else custom", () => {
    for (const expr of ["0 9 1 * *", "0 9-17 * * *", "*/7 * * * *", "nope", "0 9 * * 1,3"]) expect(fromCron(expr).every).toBe("custom");
    expect(fromCron("@daily")).toMatchObject({ every: "daily", time: "00:00" });
    expect(fromCron("0 9 * * MON-FRI").every).toBe("weekdays");
    expect(fromCron("0 9 * * fri")).toMatchObject({ every: "weekly", day: 5 });
    expect(fromCron("0 9 * * 7")).toMatchObject({ every: "weekly", day: 0 }); // 7 is Sunday too
  });

  it("says what a schedule means", () => {
    expect(describeCron("0 9 * * 1-5")).toBe("Every weekday (Monday to Friday) at 09:00");
    expect(describeCron("*/5 * * * *")).toBe("Every 5 minutes");
    expect(describeCron("0 * * * *")).toBe("Every hour, on the hour");
    expect(describeCron("30 18 * * 0")).toBe("Every Sunday at 18:30");
    expect(describeCron("0 0 1 * *")).toBe("Custom schedule");
    expect(describeCron("@monthly")).toBe("Custom schedule (@monthly)");
  });
});

describe("reading a schedule as the server does", () => {
  it("refuses what the server refuses", () => {
    expect(parseCron("* * * *")).toMatch(/5 fields/);
    expect(parseCron("0 9 * * FRI-SUN")).toEqual(parseCron("0 9 * * 5-7"));
    for (const bad of ["0 9 * * SAT-MON", "61 * * * *", "*/0 * * * *", "5-1 * * * *", "0 9 * * MON-FRY", "@sometimes"]) expect(typeof parseCron(bad)).toBe("string");
    for (const bad of ["*/5/3 * * * *", "*/1e1 * * * *", "0 9 1-5-9 * *", "0 9 - * *", "-5 * * * *"]) expect(typeof parseCron(bad), bad).toBe("string"); // shown as a valid schedule until Save
    expect(typeof parseCron("0 0 1 jan,Jul *")).toBe("object");
    expect(parseCron("0 0 1 jan-mar,DEC sun")).toEqual(parseCron("0 0 1 1-3,12 0"));
  });

  it("lists the next runs in the schedule's time zone", () => {
    const fri = new Date("2027-01-15T14:00:00Z"); // a Friday; Berlin is UTC+1 in January
    expect(nextRuns("0 9 * * 1-5", "Europe/Berlin", fri).map((d) => d.toISOString())).toEqual([
      "2027-01-18T08:00:00.000Z", "2027-01-19T08:00:00.000Z", "2027-01-20T08:00:00.000Z",
    ]);
    expect(nextRuns("*/15 * * * *", "UTC", new Date("2027-01-15T14:07:00Z")).map((d) => d.toISOString())).toEqual([
      "2027-01-15T14:15:00.000Z", "2027-01-15T14:30:00.000Z", "2027-01-15T14:45:00.000Z",
    ]);
    expect(nextRuns("0 12 1 * 1", "UTC", new Date("2026-09-30T00:00:00Z")).map((d) => d.toISOString().slice(0, 10)))
      .toEqual(["2026-10-01", "2026-10-05", "2026-10-12"]); // day of month OR day of week when both are set
    expect(nextRuns("0 0 29 2 *", "UTC", fri).map((d) => d.toISOString().slice(0, 10))).toEqual(["2028-02-29", "2032-02-29", "2036-02-29"]);
    expect(nextRuns("0 0 31 2 *", "UTC", fri)).toEqual([]); // never, and says so without a long search
    expect(nextRuns("15 10 * * *", "Asia/Kolkata", fri, 1)[0].toISOString()).toBe("2027-01-16T04:45:00.000Z"); // half an hour off UTC
    expect(nextRuns("0 9 * * *", "Mars/Base", fri)).toEqual([]);
    expect(nextRuns("nope", "UTC", fri)).toEqual([]);
  });
});
