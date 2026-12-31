import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { chooseProject, followProject, PROJECT_ID, switchProject } from "./queries";

/** A workflow reached by a link belongs to another project: the page starts over in that one. */
const storage = () => {
  const m = new Map<string, string>();
  return { getItem: (k: string) => m.get(k) ?? null, setItem: (k: string, v: string) => void m.set(k, v), removeItem: (k: string) => void m.delete(k) };
};
const went = vi.fn();
let visible: string[] = [];

beforeEach(async () => {
  went.mockReset();
  visible = ["prj_a", "prj_b"];
  vi.stubGlobal("localStorage", storage());
  vi.stubGlobal("sessionStorage", storage());
  vi.stubGlobal("location", { pathname: "/w/wf_1", reload: () => went("reload"), assign: went });
  vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(visible.map((id) => ({ id, name: id }))), { headers: { "content-type": "application/json" } })));
  await chooseProject();
});
afterEach(() => vi.unstubAllGlobals());

it("opens the workflow's project, every time it is reached from another one", async () => {
  expect(followProject("prj_a")).toBe(false); // it is this one
  for (let time = 0; time < 2; time++) {
    expect(followProject("prj_b")).toBe(true);
    await chooseProject(); // the page loaded again
    expect(PROJECT_ID).toBe("prj_b");
    switchProject("prj_a"); // back, with the project menu
    await chooseProject();
    expect(PROJECT_ID).toBe("prj_a");
  }
  expect(went.mock.calls).toEqual([["reload"], ["/"], ["reload"], ["/"]]);
});

it("does not reload for ever for a project this session may not pick, nor where storage is blocked", async () => {
  visible = ["prj_a"];
  expect(followProject("prj_hidden")).toBe(true);
  await chooseProject();
  expect(PROJECT_ID).toBe("prj_a");
  expect(followProject("prj_hidden")).toBe(false);
  vi.stubGlobal("sessionStorage", { getItem: () => { throw new Error("blocked"); } });
  expect(followProject("prj_b")).toBe(false);
  expect(went).toHaveBeenCalledTimes(1);
});
