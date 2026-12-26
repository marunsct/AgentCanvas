import { describe, expect, it } from "vitest";
import { formSchema, kindForm } from "./EvaluatorForm";

describe("formSchema", () => {
  it("turns pydantic's optional fields (anyOf X or null) into plain fields a form can show", () => {
    const s = formSchema({
      type: "object",
      properties: {
        channels: { anyOf: [{ type: "array", items: { type: "string" } }, { type: "null" }], default: null, title: "Channels" },
        mode: { enum: ["a", "b"], type: "string", default: "a" },
        either: { anyOf: [{ type: "string" }, { type: "integer" }] },
      },
    });
    const p = s.properties as Record<string, Record<string, unknown>>;
    expect(p.channels).toEqual({ type: "array", items: { type: "string", default: "" }, title: "Channels" });
    expect(p.mode.default).toBe("a");
    expect(Array.isArray(p.either.anyOf)).toBe(true); // a real choice stays a choice
  });
});

describe("kindForm", () => {
  it("offers the workflow's fields and evaluators, and leaves the config class's name out", () => {
    const composite = kindForm({ type: "object", title: "CompositeConfig", description: "x", required: ["evaluators"], properties: {
      evaluators: { type: "array", items: { type: "string" }, minItems: 1, title: "Evaluators" } } }, ["out"], ["exact", "polite"]);
    expect(composite.schema.title ?? composite.schema.description).toBeUndefined();
    expect((composite.schema.properties!.evaluators as { items: unknown }).items).toEqual({ type: "string", enum: ["exact", "polite"] });
    expect(composite.ui.evaluators).toEqual({ "ui:widget": "checkboxes" });
    const schema = kindForm({ type: "object", properties: { channel: { type: "string" }, schema: { type: "object" } } }, ["out"], []);
    expect(schema.schema.properties!.channel).toMatchObject({ examples: ["out"] });
    expect(schema.ui.schema).toEqual({ "ui:field": "json_schema" });
  });
});
