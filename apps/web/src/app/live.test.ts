import { afterEach, describe, expect, it } from "vitest";
import { setLocale } from "../i18n";
import { publishState, runState, triggerBadges, until, withSomethingLive, type LiveDeployment, type LiveTrigger, type WorkflowLive } from "./live";

const dep = (over: Partial<LiveDeployment> = {}): LiveDeployment => ({
  id: "dep_1", environment: "prod", semver: "1.2.0", active: true, created_at: "2026-12-01T00:00:00Z", draft_changed: false,
  api_url: "", mcp_url: "", a2a_url: "", share_path: null, ...over,
});
const trig = (over: Partial<LiveTrigger> = {}): LiveTrigger => ({
  id: "trg_1", kind: "cron", enabled: true, deployment_id: null, failures: 0, ...over,
});

describe("publishState", () => {
  it("says draft, live, edited since publishing, or switched off", () => {
    expect(publishState(undefined).label).toBe("Draft");
    expect(publishState({ deployments: [] }).label).toBe("Draft");
    expect(publishState({ deployments: [dep()] })).toMatchObject({ label: "Live 1.2.0", tone: "ok" });
    expect(publishState({ deployments: [dep({ draft_changed: true })] }).label).toBe("Live 1.2.0 · edited");
    expect(publishState({ deployments: [dep({ active: false })] })).toMatchObject({ label: "Switched off", tone: "warn" });
  });

  it("leads with production and counts the other environments", () => {
    const st = publishState({ deployments: [dep({ environment: "staging", semver: "1.3.0" }), dep({ id: "dep_2" })] });
    expect(st.label).toBe("Live 1.2.0 +1");
    expect(publishState({ deployments: [dep({ environment: "staging" })] }).label).toBe("Live 1.2.0 (staging)");
  });
});

describe("in German", () => {
  afterEach(async () => { await setLocale("en"); });

  it("the list's badges are German too: they were English on a German Home", async () => {
    await setLocale("de");
    expect(publishState(undefined).label).toBe("Entwurf");
    expect(runState("error").label).toBe("Fehlgeschlagen");
    expect(triggerBadges([trig()])[0].label).toBe("Zeitplan");
  });
});

describe("triggerBadges", () => {
  it("makes one badge per kind, counted, with the soonest next run", () => {
    const badges = triggerBadges([
      trig({ next_run: "2026-12-24T09:00:00Z" }), trig({ id: "trg_2", next_run: "2026-12-23T09:00:00Z" }),
      trig({ id: "trg_3", kind: "webhook", enabled: false }),
    ]);
    expect(badges.map((b) => [b.label, b.on])).toEqual([["Schedule ×2", true], ["Webhook", false]]);
    expect(badges[0].title).toContain(new Date("2026-12-23T09:00:00Z").toLocaleString());
    expect(triggerBadges([trig({ kind: "form" }), trig({ kind: "email" }), trig({ kind: "app" })]).map((b) => b.label)).toEqual(["Form", "E-mail", "App event"]);
    expect(triggerBadges(undefined)).toEqual([]);
  });
});

describe("helpers", () => {
  it("words a run status and how soon a time is", () => {
    expect(runState("error")).toEqual({ label: "Failed", tone: "err" });
    expect(runState("mystery")).toEqual({ label: "mystery", tone: "neutral" });
    const now = Date.parse("2026-12-23T12:00:00Z");
    expect(until("2026-12-23T12:00:30Z", now)).toBe("within a minute");
    expect(until("2026-12-23T12:20:00Z", now)).toBe("in 20 min");
    expect(until("2026-12-23T15:00:00Z", now)).toBe("in 3 hours");
    expect(until("2026-12-25T12:00:00Z", now)).toBe("in 2 days");
  });

  it("keeps the workflows that have a deployment or a trigger", () => {
    const w = (id: string, over: Partial<WorkflowLive> = {}): WorkflowLive =>
      ({ id, name: id, version: 1, updated_at: "", deployments: [], triggers: [], ...over });
    expect(withSomethingLive([w("a"), w("b", { deployments: [dep()] }), w("c", { triggers: [trig()] })]).map((x) => x.id)).toEqual(["b", "c"]);
  });
});
