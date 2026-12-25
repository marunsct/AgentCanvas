// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { CodeChanges as Changes } from "../api/generated";
import { useMe } from "../api/session";

const asked: string[] = [];
vi.mock("../api/client", async (real) => ({
  ...(await real<object>()),
  apiFetch: vi.fn(async (path: string) => {
    asked.push(path);
    return { path: "scripts/say it.py", before: "a = 1\nb = 2\n", after: "a = 1\nb = 3\n", note: null };
  }),
}));
const { CodeChanges, codeSummary } = await import("./CodeChanges");
const me = useMe.getState().me;
afterEach(() => { cleanup(); asked.length = 0; useMe.setState({ me }); });

const CODE: Changes = {
  added: 1, changed: 1, removed: 0, unpinned: [], missing: [],
  files: [{ path: "scripts/say it.py", change: "changed" }, { path: "tools/new.py", change: "added" }],
};

function show(code: Changes) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <CodeChanges code={code} wfId="wf_1" before="ver_1" after="ver_2" />
    </QueryClientProvider>,
  );
}

it("counts and names the files, and opens one's lines", async () => {
  show(CODE);
  const box = screen.getByTestId("code-changes");
  expect(box.textContent).toContain("1 added, 1 changed, 0 removed.");
  expect(box.textContent).toContain("tools/new.py");
  expect(asked).toEqual([]); // a file's text only when it is asked for
  fireEvent.click(screen.getByRole("button", { name: "scripts/say it.py" }));
  expect(await screen.findByText("+ b = 3")).toBeTruthy();
  expect(screen.getByText("- b = 2").className).toBe("diff-del");
  expect(asked).toEqual(["/workflows/wf_1/versions/ver_1/diff/ver_2/files/scripts/say%20it.py"]);
});

it("names the files without a way into them for someone who may not read the workspace", () => {
  useMe.setState({ me: { ...me, permissions: ["inbox.decide", "deployment.approve"] } });
  show(CODE);
  expect(screen.getByText("scripts/say it.py")).toBeTruthy();
  expect(screen.queryAllByRole("button")).toEqual([]);
});

it("says when a version is not pinned, and when nothing can be compared", () => {
  show({ ...CODE, added: 0, changed: 0, files: [], unpinned: ["1.0.0"] });
  expect(screen.getByTestId("code-changes").textContent).toMatch(/No workspace file changes\..*1\.0\.0 was saved before/);
  expect(codeSummary({ missing: ["1.0.0"] })).toContain("not in the project's history any more");
  expect(codeSummary(CODE)).toBe("2 workspace files change: scripts/say it.py, tools/new.py.");
  expect(codeSummary(null)).toBe("");
});
