// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { createMemoryRouter, RouterProvider } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

type Init = { method?: string; json?: Record<string, unknown> };
const apiFetch = vi.fn<(path: string, init?: Init) => Promise<unknown>>();
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch: (p: string, i?: Init) => apiFetch(p, i) }));
vi.mock("./LibraryPanel", async (real) => ({ ...(await real<typeof import("./LibraryPanel")>()), LibraryPanel: () => null }));

const { CodeHelp } = await import("./CodeHelp");
const { WorkspacePage } = await import("./WorkspacePage");
const { useMe } = await import("../api/session");

const as = (role: "builder" | "viewer") => useMe.setState((s) => ({ me: { ...s.me, role } }));
const queries = () => new QueryClient({ defaultOptions: { queries: { retry: false } } });
const button = (name: string | RegExp) => screen.getByRole("button", { name }) as HTMLButtonElement;

beforeEach(() => { apiFetch.mockReset(); as("builder"); });
afterEach(() => { cleanup(); useMe.setState((s) => ({ me: { ...s.me, role: "admin" } })); });

const help = (over: Partial<Parameters<typeof CodeHelp>[0]> = {}) => (
  <CodeHelp workflowId="wf_1" path="tools/a.py" content={"x = 1\n"} diagnostics={[]} selection={() => ""} onAccept={() => undefined} {...over} />
);

describe("the Copilot's help with code", () => {
  it("sends the file, the selected lines and its problems, and accepting gives back the code", async () => {
    apiFetch.mockResolvedValue({ text: "Fixed it.", code: "x = 2\n", model: "m" });
    const onAccept = vi.fn();
    const qc = queries();
    const page = (content: string) => (
      <QueryClientProvider client={qc}>
        {help({ content, onAccept, selection: () => "x", diagnostics: [{ line: 1, code: "F821", message: "undefined" } as never] })}
      </QueryClientProvider>
    );
    const { rerender } = render(page("x = 1\n"));
    expect(screen.getByRole("heading").textContent).toBe("✦ Copilot for this tool for the AI");
    expect(button("Write with Copilot").disabled).toBe(true); // nothing to write yet
    await act(async () => fireEvent.click(button("Fix 1 problem")));
    expect(apiFetch).toHaveBeenCalledWith("/workflows/wf_1/copilot/code", { method: "POST", json: {
      action: "fix", path: "tools/a.py", content: "x = 1\n", instruction: "", selection: "x", problems: ["line 1: F821 undefined"] } });
    expect(screen.getByTestId("code-diff").textContent).toBe("- x = 1+ x = 2");
    rerender(page("x = 1\ny = 1\n"));
    expect(screen.getByText(/file changed since you asked/)).toBeTruthy();
    fireEvent.click(button("Accept changes"));
    expect(onAccept).toHaveBeenCalledWith("x = 2\n");
    expect(screen.queryByTestId("code-answer")).toBeNull();
  });

  it("only explains to someone who may not change code, and says why it could not answer", async () => {
    as("viewer");
    apiFetch.mockRejectedValue(new Error("no model"));
    render(<QueryClientProvider client={queries()}>{help()}</QueryClientProvider>);
    fireEvent.change(screen.getByLabelText("what the code should do"), { target: { value: "count words" } });
    expect([button("Write with Copilot"), button("Fix"), button("Explain")].map((b) => b.disabled)).toEqual([true, true, false]);
    await act(async () => fireEvent.click(button("Explain")));
    expect((await screen.findByRole("alert")).textContent).toBe("no model");
  });

  it("needs a workflow", () => {
    render(<QueryClientProvider client={queries()}>{help({ workflowId: null })}</QueryClientProvider>);
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.getByText(/open the Workspace from a workflow/)).toBeTruthy();
  });

  it("does not offer the code written for one file in another", async () => {
    Range.prototype.getClientRects = () => Object.assign([], { item: () => null }) as unknown as DOMRectList;
    apiFetch.mockImplementation(async (path) => {
      if (path.endsWith("/copilot/code")) return { text: "Here.", code: "only for a\n", model: "m" };
      if (path.endsWith("/files")) return ["tools/a.py", "tools/b.py"].map((p) => ({ path: p, size: 1, modified: 0 }));
      const file = decodeURIComponent(path.split("/files/")[1] ?? "");
      return { path: file, content: `# ${file}\n`, diagnostics: [], version: file };
    });
    const router = createMemoryRouter([{ path: "/workflows/:id/workspace", element: <WorkspacePage /> }],
      { initialEntries: ["/workflows/wf_1/workspace?file=tools/a.py"] });
    render(<QueryClientProvider client={queries()}><RouterProvider router={router} /></QueryClientProvider>);
    const open = (f: string) => act(() => router.navigate(`/workflows/wf_1/workspace?file=${f}`));
    await screen.findByLabelText("what the code should do");
    await open("tools/b.py"); // both files have been read
    await screen.findByLabelText("what the code should do");
    await open("tools/a.py");
    await act(async () => fireEvent.click(await screen.findByRole("button", { name: "Explain" })));
    await screen.findByTestId("code-answer");
    await open("tools/b.py");
    await screen.findByLabelText("what the code should do");
    expect(screen.queryByTestId("code-answer")).toBeNull();
  });
});
