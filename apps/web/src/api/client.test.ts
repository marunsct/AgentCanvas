import { afterEach, describe, expect, it, vi } from "vitest";
import { setLocale } from "../i18n";
import { ApiError, apiFetch } from "./client";

describe("apiFetch", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("gives up on a server that never answers, with an error a person can read", async () => {
    vi.stubGlobal("fetch", vi.fn((_url: string, init: RequestInit) => new Promise((_ok, fail) => {
      init.signal?.addEventListener("abort", () => fail(init.signal!.reason));
    })));
    const err = (await apiFetch("/slow", { timeoutMs: 20 }).catch((e: unknown) => e)) as ApiError;
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(0);
    expect(err.message).toMatch(/did not answer/);
  });

  it("leaves a caller's own abort as an abort", async () => {
    vi.stubGlobal("fetch", vi.fn((_url: string, init: RequestInit) => new Promise((_ok, fail) => {
      init.signal?.addEventListener("abort", () => fail(init.signal!.reason));
    })));
    const stop = new AbortController();
    const pending = apiFetch("/slow", { signal: stop.signal }).catch((e) => e);
    stop.abort();
    expect(await pending).not.toBeInstanceOf(ApiError);
  });

  it("asks for its messages in the page's language, and names none in English", async () => {
    const fetchMock = vi.fn(async (_url: string, _init: RequestInit) => new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);
    const sent = () => [...(fetchMock.mock.lastCall![1].headers as Headers)].filter(([, v]) => v === "de");
    await apiFetch("/x");
    expect(sent()).toEqual([]);
    await setLocale("de");
    try {
      await apiFetch("/x");
      expect(sent()).toHaveLength(1);
    } finally {
      await setLocale("en");
    }
  });

  it("reads a 204 and a plain-text answer", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(null, { status: 204 })));
    expect(await apiFetch("/x", { method: "DELETE" })).toBeUndefined();
    vi.stubGlobal("fetch", vi.fn(async () => new Response("print(1)", { headers: { "content-type": "text/plain" } })));
    expect(await apiFetch<string>("/code")).toBe("print(1)");
  });

  it("does not hand a web page to a component as if it were data", async () => {
    // a proxy that answers /api with the app's own index.html (200) is the commonest deployment mistake
    vi.stubGlobal("fetch", vi.fn(async () => new Response("<!doctype html><html></html>", { headers: { "content-type": "text/html; charset=utf-8" } })));
    await expect(apiFetch("/projects/p/workflows")).rejects.toMatchObject({
      status: 200,
      message: expect.stringContaining("web page instead of data"),
    });
  });

  it("explains an HTML error page from a proxy by its status", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response("<html>Bad gateway</html>", { status: 502 })));
    await expect(apiFetch("/x")).rejects.toMatchObject({ status: 502, message: "HTTP 502" });
  });

  it("names the invalid fields and what each must be, not how many there are", async () => {
    const refuse = (errors: unknown[]) => vi.stubGlobal("fetch", vi.fn(async () =>
      new Response(JSON.stringify({ status: 422, detail: `${errors.length} invalid field(s)`, errors }), { status: 422, headers: { "content-type": "application/problem+json" } })));
    refuse([{ loc: "body.simulation.persona", msg: "String should have at least 1 character" }]);
    await expect(apiFetch("/x")).rejects.toMatchObject({ message: "simulation › persona: must not be empty" });
    refuse([
      { loc: "body.name", msg: "String should have at most 200 characters" },
      { loc: "body.rubric.0.pass_at", msg: "Input should be less than or equal to 1" },
      { loc: "body.when.str", msg: "Input should be a valid string" }, { loc: "body.when.int", msg: "Input should be a valid integer" }, // a union: once
      { loc: "body.a", msg: "Field required" }, { loc: "body.b", msg: "Field required" },
    ]);
    await expect(apiFetch("/x")).rejects.toMatchObject({
      message: "name: can have at most 200 characters; rubric 1 › pass at: must be at most 1; when: must be text and 2 more",
    });
    refuse([{ code: "E101", message: "a step is not connected" }]); // the workflow's own errors: as the server says it
    await expect(apiFetch("/x")).rejects.toMatchObject({ message: "1 invalid field(s)" });
  });
});
