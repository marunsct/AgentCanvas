import { describe, expect, it } from "vitest";
import { normalize, type Channel, type WF } from "../ir/model";
import { buildInput, draftsFrom, fromDraft, initialDrafts, inputFields } from "./inputForm";

const brief = (metadata: Record<string, unknown> = {}, extra: Channel[] = []): WF => normalize({
  id: "w", name: "brief", metadata,
  state: { channels: [
    { name: "question", type: { type: "string" }, io: "in", description: "What the brief should answer" },
    { name: "topics", type: { type: "array" }, io: "in" },
    { name: "depth", type: { type: "integer" }, io: "in" },
    { name: "strict", type: { type: "boolean" }, io: "in" },
    { name: "lead", type: { type: "object", properties: { name: {}, email: {} } }, io: "in" },
    { name: "notes", type: { type: "array" }, io: "private" },
    { name: "answer", io: "out" },
    { name: "draft" }, // read and written by the steps: behind "More fields"
    ...extra,
  ] },
});

describe("run input form", () => {
  it("has a field per input, typed by its schema, with the state field's description", () => {
    const fields = inputFields(brief());
    expect(fields.map((f) => [f.name, f.kind, f.primary])).toEqual([
      ["question", "string", true], ["topics", "lines", true], ["depth", "integer", true], ["strict", "boolean", true],
      ["lead", "object", true], ["draft", "string", false],
    ]);
    expect(fields[0].description).toBe("What the brief should answer");
    expect(fields[4].properties).toEqual(["name", "email"]);
  });

  it("puts what a block reads and no block writes first, and marks what must be filled in", () => {
    const wf = normalize({ ...brief({}, [{ name: "tone" }, { name: "summary" }, { name: "score", type: { type: "number", "x-required": true } }]),
      nodes: [
        { id: "a", type: "core.llm", name: "a", config: { prompt: "{{ state.tone }} {{ state['summary'] }} {{ state.score }}", output: "draft" } },
        { id: "b", type: "core.set", name: "b", config: { values: { score: "1" } } },
        { id: "c", type: "core.code", name: "c", config: { writes: ["summary"] } },
      ] });
    const fields = inputFields(wf);
    expect(fields.filter((f) => ["tone", "summary", "score", "draft"].includes(f.name)).map((f) => [f.name, f.primary, f.required]))
      .toEqual([["draft", false, undefined], ["tone", true, undefined], ["summary", false, undefined], ["score", false, true]]);
  });

  it("asks for JSON, not for lines, where a list does not hold texts", () => {
    const kind = (type: object, sample?: unknown) => inputFields(normalize({ id: "w", name: "w", metadata: sample ? { sample_input: { x: sample } } : {},
      state: { channels: [{ name: "x", type, io: "in" }] } } as never))[0].kind;
    expect(kind({ type: "array", items: { type: "number" } })).toBe("list");
    expect(kind({ type: "array" }, [1, 2])).toBe("list");
    expect(kind({ type: "array", items: { type: "string" } }, [1])).toBe("lines");
    expect(fromDraft({ name: "x", kind: "list", primary: true }, "  ")).toEqual({ value: [] });
    expect(fromDraft({ name: "x", kind: "object", primary: true }, "")).toEqual({ value: {} });
  });

  it("offers a data field's choices, and takes no other", () => {
    const of = (type: object, extra: object = {}) => inputFields(normalize({ id: "w", name: "w", state: { channels: [{ name: "x", type, io: "in", ...extra }] } } as never))[0];
    const size = of({ type: "string", enum: ["S", "M"] });
    expect(size.options).toEqual(["S", "M"]);
    expect(fromDraft(size, "M")).toEqual({ value: "M" });
    expect(fromDraft(size, "")).toEqual({ value: "" }); // left empty
    expect(fromDraft(size, "Other").error).toBe("one of: S, M");
    expect(fromDraft(of({ type: "integer", enum: [1, 2] }), "2")).toEqual({ value: 2 });
    expect(fromDraft(of({ enum: [1, "b"] }), "1")).toEqual({ value: 1 });
    const several = of({ type: "array", items: { type: "string", enum: ["a", "b"] } });
    expect(fromDraft(several, "a\nb")).toEqual({ value: ["a", "b"] });
    expect(fromDraft(several, "a\nc").error).toBe("one of: a, b");
  });

  it("takes a date only when it exists", () => {
    const of = (type: object) => inputFields(normalize({ id: "w", name: "w", state: { channels: [{ name: "x", type, io: "in" }] } } as never))[0];
    const day = of({ type: "string", format: "date" });
    expect(fromDraft(day, "2028-02-29")).toEqual({ value: "2028-02-29" });
    expect(fromDraft(day, "")).toEqual({ value: "" });
    for (const bad of ["2027-02-31", "31.12.2027", "2027-13-01"]) expect(fromDraft(day, bad).error, bad).toContain("a date that exists");
    expect(of({ type: "string", "x-input": "date" }).input).toBe("date"); // a form that asks for a date
    const at = of({ type: "string", format: "date-time" });
    expect(fromDraft(at, "2027-02-28T14:30")).toEqual({ value: "2027-02-28T14:30" });
    expect(fromDraft(at, "2027-02-31T14:30").error).toContain("a date and time that exist");
  });

  it("starts from the workflow's sample input (a template's), not empty fields", () => {
    const wf = brief({ sample_input: { question: "Which energy grows fastest?", topics: ["solar", "wind"], lead: { name: "Ada" } } });
    const fields = inputFields(wf);
    expect(initialDrafts(wf, fields)).toMatchObject({ question: "Which energy grows fastest?", topics: "solar\nwind", depth: "", strict: false });
    expect(buildInput(fields, initialDrafts(wf, fields), {}).input).toEqual({
      question: "Which energy grows fastest?", topics: ["solar", "wind"], strict: false, lead: { name: "Ada" },
    });
  });

  it("follows the workflow's state: a field added later shows, edits of a removed one are not sent", () => {
    const edited = { question: "mine", gone: "old" };
    const later = brief({ sample_input: { question: "q" } }, [{ name: "audience", io: "in" }]);
    const fields = inputFields(later);
    expect(fields.map((f) => f.name)).toContain("audience");
    const { input } = buildInput(fields, initialDrafts(later, fields), edited);
    expect(input).toMatchObject({ question: "mine", audience: "" });
    expect(input).not.toHaveProperty("gone");
  });

  it("shows and sends a field a block reads that no block writes, as the guided build's tone", () => {
    const wf = normalize({
      ...brief(),
      nodes: [
        { id: "n_ask", type: "core.llm", name: "ask", config: { prompt: "In a {{ state.tone }} tone: {{ state['question'] }}", output: "draft" } },
      ],
      state: { channels: [...brief().state.channels, { name: "tone" }] },
    } as unknown as WF);
    const fields = inputFields(wf);
    expect(fields.find((f) => f.name === "tone")?.primary).toBe(true);
    expect(fields.find((f) => f.name === "draft")?.primary).toBe(false); // the prompt's output: a step writes it
    expect(buildInput(fields, initialDrafts(wf, fields), {}).input).toHaveProperty("tone", "");
  });

  it("sends the other fields only once they are filled in", () => {
    const wf = brief();
    const fields = inputFields(wf);
    expect(buildInput(fields, initialDrafts(wf, fields), {}).input).not.toHaveProperty("draft");
    expect(buildInput(fields, initialDrafts(wf, fields), { draft: "v1" }).input).toHaveProperty("draft", "v1");
  });

  it("says which fields cannot be read", () => {
    const wf = brief();
    const fields = inputFields(wf);
    const { errors } = buildInput(fields, initialDrafts(wf, fields), { depth: "2.5", lead: "{ name: Ada" });
    expect(errors).toEqual({ depth: "a whole number", lead: "valid JSON" });
    expect(fromDraft(fields[4], "[1]")).toEqual({ error: "a JSON object: { … }" });
    expect(fromDraft(fields[2], "3")).toEqual({ value: 3 });
  });

  it("takes a conversation's first message as text", () => {
    const wf = normalize({ id: "w", name: "c", metadata: { sample_input: { messages: [{ role: "user", content: "Hi there" }] } },
      state: { channels: [{ name: "messages", reducer: "add_messages" }, { name: "lang", io: "in" }] } });
    const fields = inputFields(wf);
    expect(initialDrafts(wf, fields).messages).toBe("Hi there");
    expect(buildInput(fields, initialDrafts(wf, fields), {}).input).toEqual({ messages: [{ role: "user", content: "Hi there" }], lang: "" });
  });

  it("reads JSON back into the form", () => {
    const fields = inputFields(brief());
    expect(draftsFrom(fields, { question: "q", topics: ["a", "b"], depth: 2, unknown: 1 })).toEqual({ question: "q", topics: "a\nb", depth: "2" });
  });
});

describe("labels (HELP-4)", () => {
  it("shows a field by its schema's title when it has one", () => {
    const wf = normalize({ id: "l", name: "l", state: { channels: [
      { name: "who", type: { type: "string", title: " Your name " }, io: "in" }, { name: "plain", type: { type: "string" }, io: "in" },
    ] }, nodes: [], edges: [] });
    expect(inputFields(wf).map((f) => f.label)).toEqual(["Your name", undefined]);
  });
});

describe("fields the workflow writes itself", () => {
  it("does not ask for a flag a check writes, nor for what a script or a helper returns", () => {
    const wf = normalize({ id: "a", name: "a", state: { channels: [
      { name: "request", type: { type: "string" }, io: "in" }, { name: "suspicious", type: { type: "boolean" } }, { name: "total", type: { type: "number" } },
    ] }, nodes: [
      { id: "n_g", type: "guard.injection", name: "g", config: { input: "request", on_fail: "flag", flag_output: "suspicious" } },
      { id: "n_s", type: "core.script", name: "s", config: { import_path: "x:y", writes: ["total"] } },
      { id: "n_t", type: "core.set", name: "t", config: { values: { out: "{{ state.suspicious }} {{ state.total }}" } } },
    ], edges: [] });
    expect(inputFields(wf).filter((f) => f.primary).map((f) => f.name)).toEqual(["request"]);
  });
});
