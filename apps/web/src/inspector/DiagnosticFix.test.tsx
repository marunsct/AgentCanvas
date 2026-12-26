// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Diagnostic } from "../api/types";
import { triage } from "../test/fixtures";

const role = { builder: true };
vi.mock("../api/session", () => ({ can: () => role.builder, canOrg: () => true, ME: { role: "builder" } }));
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch: vi.fn(() => new Promise(() => undefined)) }));

const { useEditor } = await import("../editor/store");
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
