import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  answerQuestion, closeConversation, loadConversation, loadShare, rate, sendForm, sendMessage, ShareError, uploadShareFile, visitorId, type ShareEvent,
} from "./share";

/** The public chat page's requests: what each sends, that none carries the signed-in person's session, and what a refusal says. */
const fetchMock = vi.fn();
const kept = new Map<string, string>();
const storage = { getItem: (k: string) => kept.get(k) ?? null, setItem: (k: string, v: string) => void kept.set(k, v) };
const json = (body: unknown, status = 200, headers: Record<string, string> = {}) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json", ...headers } });
const call = (i = 0) => {
  const [url, init = {}] = fetchMock.mock.calls[i] as [string, RequestInit?];
  return { url, init, body: typeof init.body === "string" ? JSON.parse(init.body) : init.body };
};

beforeEach(() => { kept.clear(); fetchMock.mockReset(); vi.stubGlobal("fetch", fetchMock); vi.stubGlobal("localStorage", storage); });
afterEach(() => vi.unstubAllGlobals());

describe("the visitor's secret", () => {
  it("stays the same in this browser, and a garbled one is replaced", () => {
    const mine = visitorId();
    expect(mine).toMatch(/^[0-9a-f]{48}$/);
    expect(visitorId()).toBe(mine);
    kept.set("agentcanvas.share.visitor", "x y");
    expect(visitorId()).not.toBe("x y");
  });

  it("lasts as long as the page where storage is blocked, as in some frames", () => {
    vi.stubGlobal("localStorage", { getItem: () => { throw new Error("blocked"); } });
    expect(visitorId()).toBe(visitorId());
  });
});

describe("requests of the chat page", () => {
  const ok = () => fetchMock.mockImplementation(async () => new Response(""));

  it("never send the cookies or the token of someone signed in to the app", async () => {
    fetchMock.mockImplementation(async () => json({}));
    const file = new File(["x"], "a.txt");
    const none = () => undefined;
    for (const ask of [
      () => loadShare("sh_x"), () => loadConversation("sh_x"), () => closeConversation("sh_x"), () => uploadShareFile("sh_x", file),
      () => rate("sh_x", "r1", "up"), () => sendMessage("sh_x", "hi", null, none), () => sendForm("sh_x", {}, none),
      () => answerQuestion("sh_x", "t1", { id: "i1", kind: "input", question: "?" }, { text: "y" }, none),
    ]) await ask();
    expect(fetchMock).toHaveBeenCalledTimes(8);
    for (let i = 0; i < 8; i++) {
      expect(call(i).init.credentials, call(i).url).toBe("omit");
      expect(new Headers(call(i).init.headers).has("authorization")).toBe(false);
    }
  });

  it("carry the conversation, the files and the answer only when there are any", async () => {
    ok();
    const visitor = visitorId();
    await sendMessage("sh_x", "hi", null, () => undefined);
    await sendMessage("sh_x", "", "th/1", () => undefined, undefined, [{ kind: "file", id: "fil_1", name: "a", media_type: "text/plain", size: 1 }]);
    await answerQuestion("sh_x", "th/1", { id: "i1", kind: "approval", question: "ok?" }, { approve: false }, () => undefined);
    await sendForm("sh_x", { who: "Ada" }, () => undefined);
    expect([0, 1, 2, 3].map((i) => call(i).body)).toEqual([
      { message: "hi", visitor }, { message: "", visitor, thread_id: "th/1", files: ["fil_1"] },
      { visitor, interrupt_id: "i1", approve: false }, { input: { who: "Ada" }, visitor },
    ]);
    expect(call(2).url).toBe("/api/v1/share/sh_x/threads/th%2F1/resume");
  });
});

describe("what a refusal says to a visitor", () => {
  const refused = async (res: Response) => { fetchMock.mockResolvedValueOnce(res); return loadShare("sh_x").then(() => null, (e: ShareError) => e); };

  it("is the server's own reason only where it is meant for them", async () => {
    expect(await refused(json({ detail: "internal: table share_links" }, 500))).toMatchObject({ status: 500, message: "Something went wrong. Please try again." });
    expect((await refused(json({ detail: "this assistant does not take files" }, 422)))?.message).toBe("this assistant does not take files");
    expect((await refused(json({ detail: "1 invalid field(s)", errors: [{ loc: "body.message", msg: "String should have at most 20000 characters" }] }, 422)))?.message)
      .toMatch(/^message: .*20000/);
    expect((await refused(new Response("<html>", { status: 502 })))?.message).toBe("Something went wrong. Please try again.");
  });

  it("of the conversation kept, of closing it, or of a file is not passed over", async () => {
    fetchMock.mockImplementation(async () => json({}, 404));
    await expect(uploadShareFile("sh_x", new File(["x"], "a.txt"))).rejects.toMatchObject({ status: 404 });
    await expect(loadConversation("sh_x")).rejects.toMatchObject({ status: 404 });
    await expect(closeConversation("sh_x")).rejects.toMatchObject({ status: 404 });
  });

  it("names the time a limit for the day ends", async () => {
    expect((await refused(json({}, 429, { "retry-after": "7200" })))?.message).toMatch(/for today/);
    expect((await refused(json({}, 429, { "retry-after": "30" })))?.message).toMatch(/wait a minute/);
  });

  it("before an answer began is thrown, not taken for an empty answer", async () => {
    fetchMock.mockResolvedValueOnce(json({ detail: "write a message or attach a file" }, 422));
    const seen: ShareEvent[] = [];
    await expect(sendMessage("sh_x", "", null, (e) => seen.push(e))).rejects.toBeInstanceOf(ShareError);
    expect(seen).toEqual([]);
  });
});

describe("an answer cut into pieces by the network", () => {
  it("is whole again, also where a letter was split", async () => {
    const bytes = new TextEncoder().encode('data: {"type":"TEXT_MESSAGE_CONTENT","delta":"Grüße 👋"}\n\n');
    fetchMock.mockResolvedValueOnce(new Response(new ReadableStream({ start(c) { for (const b of bytes) c.enqueue(new Uint8Array([b])); c.close(); } })));
    const seen: ShareEvent[] = [];
    await sendMessage("sh_x", "hi", null, (e) => seen.push(e));
    expect(seen).toEqual([{ type: "TEXT_MESSAGE_CONTENT", delta: "Grüße 👋" }]);
  });
});
