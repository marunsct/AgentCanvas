// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Diagnostic } from "../api/types";
import { manifests, triage } from "../test/fixtures";

const role = { builder: true };
vi.mock("../api/session", () => ({ can: () => role.builder, canOrg: () => true, ME: { role: "builder" } }));
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch: vi.fn(() => new Promise(() => undefined)) }));

const { useEditor } = await import("../editor/store");
const { HOLDS } = await import("./DiagnosticFix");
const { ProblemsPanel } = await import("../problems/ProblemsPanel");

const problem = (d: Partial<Diagnostic>) => {
  useEditor.setState({ wf: triage(), workflowId: null, pending: [], notice: null, diagnostics: [{ code: "E071", severity: "error", node_id: "n_cls", message: "…", ...d }] });
  render(<ProblemsPanel />);
};
const wf = () => useEditor.getState().wf!;
beforeEach(() => { role.builder = true; });
afterEach(cleanup);

describe("E071, memory kept per user", () => {
  it("is solved with one click: the workflow is told who the run is for", () => {
    problem({});
    fireEvent.click(screen.getByRole("button", { name: /^Add user_id/ }));
    expect(wf().context.fields).toMatchObject([{ name: "user_id", source: "user", required: false }]);
  });

  it("leaves a user_id the caller fills in alone: anyone could be named in it", () => {
    problem({});
    const given = { name: "user_id", type: { type: "string" }, source: "input" as const };
    cleanup();
    useEditor.setState({ wf: { ...triage(), context: { fields: [given] } } });
    render(<ProblemsPanel />);
    fireEvent.click(screen.getByRole("button", { name: /^Add user_id_2/ }));
    expect(wf().context.fields).toMatchObject([given, { name: "user_id_2", source: "user" }]);
  });

  it("offers nothing to someone who cannot edit", () => {
    role.builder = false;
    problem({});
    expect(screen.queryByRole("button", { name: /^Add/ })).toBeNull();
  });
});

describe("E021 and E023, a data field that does not exist", () => {
  const add = (d: Partial<Diagnostic>, node?: { type: string }) => {
    problem({ code: "E021", ...d });
    if (node) {
      const base = triage();
      cleanup();
      useEditor.setState({ wf: { ...base, state: { channels: [] }, nodes: [{ id: "n_new", name: "new", config: {}, ...node }] } });
      render(<ProblemsPanel />);
    }
    fireEvent.click(screen.getByRole("button", { name: `Add the data field “${d.field}”` }));
    return wf().state.channels.find((c) => c.name === d.field);
  };

  it.each([
    ["action.add_row", "config.output", "row_result", { type: { type: "object" }, io: "out" }],
    ["knowledge.search", "config.output", "passages", { type: { type: "array" }, io: "out" }],
    ["core.llm", "config.output", "reply", { type: { type: "string" }, io: "out" }],
    ["core.agent", null, "messages", { type: { type: "array" }, reducer: "add_messages", storage: "delta" }],
  ])("is added as %s needs it", (type, path, field, holds) => {
    expect(add({ node_id: "n_new", path, field }, { type })).toEqual({ name: field, ...holds });
  });

  it("is asked for when the run starts where a step only reads it", () => {
    expect(add({ code: "E023", field: "customer" })).toEqual({ name: "customer", type: { type: "string" } });
  });

  it("knows only settings that exist", () => {
    for (const key of Object.keys(HOLDS)) {
      const at = key.lastIndexOf(".");
      const props = manifests.get(key.slice(0, at))?.config_schema?.properties as Record<string, { format?: string }>;
      expect(props?.[key.slice(at + 1)]?.format, key).toBe("channel");
    }
  });

  it("is not offered when the field is there by now, or the problem names none", () => {
    problem({ code: "E021", field: triage().state.channels[0].name });
    expect(screen.queryByRole("button", { name: /^Add/ })).toBeNull();
    cleanup();
    problem({ code: "E021" });
    expect(screen.queryByRole("button", { name: /^Add/ })).toBeNull();
  });
});
