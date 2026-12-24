// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { triage } from "../test/fixtures";

const asked: string[] = [];
vi.mock("../api/client", () => ({
  API_BASE: "/api/v1",
  ApiError: class extends Error {},
  apiDownload: vi.fn(async () => undefined),
  apiFetch: vi.fn(async (path: string) => {
    asked.push(path);
    if (path === "/frameworks") {
      return [
        { id: "langchain", label: "LangGraph", nodes: { "*": "native" } },
        { id: "crewai", label: "CrewAI", nodes: { "*": "native" } },
        { id: "echo", label: "Echo", nodes: { "*": "native" } },
      ];
    }
    if (path.includes("/export/plan")) {
      return {
        targets: [{ id: "local", label: "Your computer (Docker)", summary: "" },
          { id: "kubernetes", label: "Kubernetes (Helm)", summary: "" }],
        prerequisites: {
          label: "Kubernetes (Helm)", summary: "A CrewAI service on Kubernetes.", tools: [], keys: [],
          deploy_settings: [], hosts: [], sizing: "2 pods.",
          database: { needed: true, why: "it pauses for people", where: "a managed Postgres", shared: true },
        },
      };
    }
    if (path.includes("/bridges")) return { targets: [], not_offered: [] };
    return [];
  }),
}));
vi.mock("./GitSync", () => ({ GitSync: () => null }));

const { useEditor } = await import("../editor/store");
const { ExportSection } = await import("./ExportSection");

const withQueries = (ui: ReactNode) =>
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>;
afterEach(() => {
  cleanup();
  asked.length = 0;
});

describe("the Export box (DEV-11)", () => {
  it("offers a CrewAI workflow the deploy kit: where it will run, and what that needs", async () => {
    useEditor.setState({ wf: { ...triage(), framework: "crewai" }, workflowId: "wf_1" });
    render(withQueries(<ExportSection wfId="wf_1" versions={[]} />));
    fireEvent.click(screen.getByTestId("export-open"));
    expect(await screen.findByRole("option", { name: /CrewAI service, with the deploy kit/ })).toBeTruthy();
    expect(screen.getByLabelText("Where it will run")).toBeTruthy();
    expect((await screen.findByTestId("export-needs")).textContent).toContain("A CrewAI service on Kubernetes.");
    expect(asked.some((p) => p.startsWith("/workflows/wf_1/export/plan?target=local"))).toBe(true);
    expect(screen.queryByTestId("export-framework-note")).toBeNull(); // its own framework: nothing to explain
  });

  it("writes a LangGraph workflow for CrewAI with the kit too, and says the workflow stays as it is", async () => {
    useEditor.setState({ wf: triage(), workflowId: "wf_1" });
    render(withQueries(<ExportSection wfId="wf_1" versions={[]} />));
    fireEvent.click(screen.getByTestId("export-open"));
    const pick = screen.getByLabelText("Framework") as HTMLSelectElement;
    await screen.findByRole("option", { name: "CrewAI" });
    fireEvent.change(pick, { target: { value: "fw:crewai" } });
    expect(screen.getByTestId("export-framework-note").textContent).toContain("A CrewAI project with its service");
    expect(screen.getByLabelText("Where it will run")).toBeTruthy();
    await screen.findByTestId("export-needs");
    expect(asked.some((p) => p.includes("/export/plan?") && p.includes("framework=crewai"))).toBe(true);
  });

  it("gives the Echo demo engine no deploy kit", () => {
    useEditor.setState({ wf: { ...triage(), framework: "echo" }, workflowId: "wf_1" });
    render(withQueries(<ExportSection wfId="wf_1" versions={[]} />));
    fireEvent.click(screen.getByTestId("export-open"));
    expect(screen.queryByLabelText("Where it will run")).toBeNull();
    expect(screen.getByTestId("export-framework-note").textContent).toContain("no deploy kit");
    expect(asked.some((p) => p.includes("/export/plan"))).toBe(false);
  });
});
