// @vitest-environment jsdom
import { describe, expect, it, vi } from "vitest";
import { applyAll } from "../ir/commands";
import { triage } from "../test/fixtures";
import { copySelection, freeOffset, loadClip, pasteCommands, saveClip } from "./clipboard";

describe("copy/paste", () => {
  it("re-identifies nodes, keeps internal edges and makes names unique", () => {
    const wf = triage();
    const clip = copySelection(wf, ["n_ag", "r_smart", "r_send"], { n_ag: { x: 10, y: 20 } })!;
    expect(clip.edges.map((e) => e.id).sort()).toEqual(["w2", "w3"]);
    const { commands, positions, ids } = pasteCommands(wf, clip);
    const next = applyAll(wf, commands);
    expect(next.nodes.length).toBe(wf.nodes.length + 1);
    expect(next.resources.map((r) => r.name)).toContain("smart_model_2");
    const pasted = next.nodes.find((n) => ids.includes(n.id))!;
    expect(pasted.name).toBe("reply_drafter_2");
    expect(Object.values(positions)).toEqual([{ x: 50, y: 60 }]);
    expect(next.edges.filter((e) => ids.includes(e.target.node)).length).toBe(2);
  });

  it("leaves out the arrows from Start and to Finish, which select all picks too", () => {
    const wf = triage();
    const all = ["START", "END", ...wf.nodes.map((n) => n.id), ...wf.resources.map((r) => r.id)];
    const { commands, ids } = pasteCommands(wf, copySelection(wf, all, {})!);
    const next = applyAll(wf, commands);
    const arrows = next.edges.slice(wf.edges.length);
    expect(arrows).toHaveLength(wf.edges.filter((e) => e.source.node !== "START" && e.target.node !== "END").length);
    expect(arrows.every((e) => ids.includes(e.source.node) && ids.includes(e.target.node))).toBe(true); // was undefined: the server refused the whole paste
  });

  it("copies add-ons alone, and nothing where no block is picked", () => {
    expect(copySelection(triage(), ["r_smart"], {})?.resources.map((r) => r.id)).toEqual(["r_smart"]);
    expect(copySelection(triage(), ["START", "e1"], {})).toBeNull();
    localStorage.setItem("agentcanvas.clipboard", '{"positions":{}}'); // of another version of the app
    expect(loadClip()).toBeNull();
    localStorage.clear();
  });

  it("moves a second paste on, rather than on top of the first (T2-6)", () => {
    const clip = copySelection(triage(), ["n_ag"], { n_ag: { x: 10, y: 20 } })!;
    expect(freeOffset(clip, [{ x: 10, y: 20 }])).toBe(40);
    expect(freeOffset(clip, [{ x: 10, y: 20 }, { x: 50, y: 60 }])).toBe(80);
    expect(freeOffset(clip, [{ x: 10, y: 20 }, { x: 50, y: 60 }, { x: 90, y: 100 }])).toBe(120);
  });

  it("keeps the copied blocks in the browser for a reload and the other tabs (T2-I4)", async () => {
    const clip = copySelection(triage(), ["n_ag"], { n_ag: { x: 10, y: 20 } })!;
    saveClip(clip);
    vi.resetModules();
    const reloaded = await import("./clipboard"); // the page loaded again: nothing in memory
    expect(reloaded.loadClip()).toEqual(clip);
    localStorage.clear();
    expect(loadClip()).toBeNull();
    localStorage.setItem("agentcanvas.clipboard", '{"nodes": 1}');
    expect(loadClip()).toBeNull(); // not a copy
  });

  it("still pastes in this tab when the browser keeps nothing", () => {
    const full = vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => { throw new Error("full"); });
    const clip = copySelection(triage(), ["n_ag"], {})!;
    saveClip(clip);
    full.mockRestore();
    expect(loadClip()).toEqual(clip);
  });
});
