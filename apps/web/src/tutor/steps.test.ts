import { describe, expect, it } from "vitest";
import { applyAll } from "../ir/commands";
import type { WF } from "../ir/model";
import { built, currentStep, FALLBACK_MODEL, STARTER_PROMPT, starterCommands, STEPS } from "./steps";

const base = { id: "wf", name: "t", kind: "workflow", nodes: [], edges: [], resources: [], state: { channels: [] } } as unknown as WF;
const idle = { finished: false, interrupted: false };
const ran = { finished: true, interrupted: false };
const flow = (id: string, a: string, b: string) => ({ id, kind: "flow", source: { node: a }, target: { node: b } });

describe("the guided build's starter", () => {
  it("is Start → Ask AI → Finish with question and answer, and following the project's model", () => {
    const wf = applyAll(base, starterCommands({ model: "ollama:qwen3" }));
    expect(wf.state.channels.map((c) => [c.name, c.io])).toEqual([["question", "in"], ["answer", "out"]]);
    expect(wf.nodes).toHaveLength(1);
    expect(wf.nodes[0]).toMatchObject({ type: "core.llm", config: { prompt: STARTER_PROMPT, output: "answer" } });
    expect(wf.resources[0]).toMatchObject({ type: "model.chat", config: { model: "ollama:qwen3", use_project_model: true } });
    expect(wf.edges.map((e) => `${e.kind}:${e.source.node}>${e.target.node}`))
      .toEqual(["flow:START>n_ask", "flow:n_ask>END", "wiring:r_model>n_ask"]);
  });

  it("plugs in the templates' model when the project has none", () => {
    const wf = applyAll(base, starterCommands(null));
    expect(wf.resources[0]).toMatchObject({ type: "model.chat", config: FALLBACK_MODEL });
  });
});

describe("guided build steps", () => {
  it("start with a run, so the first result comes in the first step", () => {
    const wf = applyAll(base, starterCommands({ model: "ollama:qwen3" }));
    expect(STEPS[currentStep(wf, idle)].id).toBe("run");
    expect(STEPS[currentStep(wf, ran)].id).toBe("state");
  });

  it("advance as the workflow gains a data field it uses, a path and an approval", () => {
    let wf = applyAll(base, starterCommands({ model: "ollama:qwen3" }));
    wf = { ...wf, state: { channels: [...wf.state.channels, { name: "tone" }] } } as WF;
    expect(STEPS[currentStep(wf, ran)].id).toBe("state"); // the field exists but nothing reads it yet
    wf = { ...wf, nodes: wf.nodes.map((n) => ({ ...n, config: { ...n.config, prompt: "In a {{ state.tone }} tone: {{ state.question }}" } })) } as WF;
    expect(STEPS[currentStep(wf, ran)].id).toBe("route");
    const router = { id: "n_r", type: "core.router", name: "pick", config: { cases: [] } };
    const loose = { ...wf, nodes: [...wf.nodes, router], edges: [...wf.edges, flow("e_r", "START", "n_r")] } as unknown as WF;
    expect(STEPS[currentStep(loose, ran)].id).toBe("route"); // a dead end: no path from it reaches Finish
    wf = { ...loose, edges: [...loose.edges, flow("e_d", "n_r", "n_ask")] } as unknown as WF;
    expect(STEPS[currentStep(wf, ran)].id).toBe("route"); // the old arrow from Start is still there: Ask AI runs twice
    wf = { ...wf, edges: wf.edges.filter((e) => e.id !== "e_start") } as WF;
    expect(STEPS[currentStep(wf, ran)].id).toBe("approval");
    wf = {
      ...wf, nodes: [...wf.nodes, { id: "n2", type: "core.approval", name: "ok", config: {} }],
      edges: [...wf.edges.filter((e) => e.id !== "e_end"), flow("e3", "n_ask", "n2"), flow("e4", "n2", "END")],
    } as unknown as WF;
    expect(currentStep(wf, ran)).toBe(STEPS.length - 1); // needs a paused run
    expect(currentStep(wf, { finished: true, interrupted: true })).toBe(STEPS.length);
    expect(built(wf)).toBe(true);
    const past = { ...wf, edges: [...wf.edges, flow("e_end", "n_ask", "END")] } as unknown as WF;
    expect(built(past)).toBe(false); // Finish is also reached without asking
    const branch = { ...wf, edges: [...wf.edges, { id: "e_c", kind: "flow", source: { node: "n_r", port: "case:0" }, target: { node: "END" } }] } as unknown as WF;
    expect(built(branch)).toBe(true); // another of the router's paths is no bypass
  });

  it("need the approval on a connected Start-to-Finish path", () => {
    const wf = {
      ...applyAll(base, starterCommands({ model: "ollama:qwen3" })),
      nodes: [{ id: "n2", type: "core.approval", name: "ok", config: {} }],
    } as unknown as WF;
    const done = { ...wf, state: { channels: [{ name: "tone" }] }, nodes: [...wf.nodes,
      { id: "n_ask", type: "core.llm", config: { prompt: "{{ state.tone }}" } }, { id: "n_r", type: "core.router" }],
    edges: [flow("e1", "START", "n_r"), flow("e2", "n_r", "n_ask"), flow("e3", "n_ask", "END")] } as unknown as WF;
    expect(currentStep(done, { finished: true, interrupted: true })).toBe(STEPS.length - 1); // the approval is not connected
  });
});
