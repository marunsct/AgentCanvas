import { describe, expect, it } from "vitest";
import { configErrors, configPath } from "./configErrors";

const schema = {
  type: "object" as const, required: ["name"],
  properties: {
    name: { type: "string" as const, minLength: 1 },
    cases: { type: "array" as const, items: { type: "object" as const, properties: { when: { type: "string" as const } } } },
  },
};

describe("configErrors", () => {
  it("asks for a required setting that is missing or empty in the same words", () => {
    for (const config of [{}, { name: "" }]) expect(configErrors(schema, config)).toEqual({ name: { __errors: ["Fill this in."] } });
    expect(configErrors(schema, { name: "a" })).toEqual({});
  });

  it("puts the server's findings at their setting, once, and leaves other problems to the list above", () => {
    const e004 = (path: string | null, message: string) => ({ code: "E004", severity: "error" as const, path, message });
    const errors = configErrors(schema, { cases: [{}, {}] }, [
      e004("config.name", "'x' needs “Name”"), e004("config.cases[1].when", "'x': not this"), e004(null, "'x': all of it"),
      { ...e004("config.cases", "other"), code: "E021" },
    ]);
    expect(errors).toEqual({ name: { __errors: ["Fill this in."] }, cases: { 1: { when: { __errors: ["not this"] } } } });
  });

  it("asks for a setting only the server knows is needed in those words too (an app connector's Server URL)", () => {
    const d = { code: "E004", severity: "error" as const, path: "config.url", message: "'app' needs “Server URL”" };
    expect(configErrors({ type: "object", properties: { url: { type: "string" } } }, {}, [d])).toEqual({ url: { __errors: ["Fill this in."] } });
  });

  it("reads a config path", () => {
    expect(configPath("config.cases[1].when")).toEqual(["cases", 1, "when"]);
    expect(configPath("prompts.prompt")).toBeNull();
  });
});
