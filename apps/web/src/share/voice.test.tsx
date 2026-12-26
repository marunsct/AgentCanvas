// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ShareInfo } from "./share";

/** The browser's speech recognition, as Chrome and Safari offer it (webkit-prefixed), driven by the test. */
class FakeRecognition {
  static last: FakeRecognition | null = null;
  lang = "";
  interimResults = false;
  continuous = true;
  maxAlternatives = 0;
  started = false;
  onresult: ((e: unknown) => void) | null = null;
  onerror: ((e: { error: string }) => void) | null = null;
  onend: (() => void) | null = null;
  constructor() { FakeRecognition.last = this; }
  start() { this.started = true; }
  stop() { this.onend?.(); }
  abort() { this.started = false; }
  hear(parts: [string, boolean][]) {
    const results = parts.map(([t, isFinal]) => ({ isFinal, 0: { transcript: t } }));
    this.onresult?.({ resultIndex: 0, results });
  }
}
const spoken: { text: string; lang: string }[] = [];
const synth = { speak: vi.fn((u: { text: string; lang: string }) => spoken.push({ text: u.text, lang: u.lang })), cancel: vi.fn() };

const info = vi.hoisted(() => ({ value: {} as ShareInfo }));
const sendMessage = vi.fn(async (_t: string, _m: string, _th: string | null, on: (e: unknown) => void) => {
  on({ type: "RUN_STARTED", runId: "run_1", threadId: "th_1" });
  on({ type: "RUN_FINISHED", runId: "run_1", threadId: "th_1", status: "success", answer: "It is **sunny** today, see https://x.example", interrupts: [] });
});
vi.mock("./share", async (orig) => ({
  ...(await orig<typeof import("./share")>()),
  tokenFromPath: () => "sh_abc",
  loadShare: vi.fn(async () => info.value),
  sendMessage,
  loadConversation: vi.fn(async () => ({ thread_id: null, busy: false, messages: [] })),
  closeConversation: vi.fn(async () => undefined),
  isEmbed: () => false,
}));

const { SharePage } = await import("./SharePage");
const { listenError, speakable, recognitionCtor } = await import("./voice");

const base: ShareInfo = { title: "Weather", greeting: "", suggestions: [], input: { field: "question", chat: false } };
beforeEach(() => {
  info.value = { ...base, voice: true };
  Object.assign(window, { webkitSpeechRecognition: FakeRecognition, speechSynthesis: synth, SpeechSynthesisUtterance: class { constructor(public text: string) {} lang = ""; } });
  FakeRecognition.last = null;
  spoken.length = 0;
  synth.speak.mockClear();
  sendMessage.mockClear();
});
afterEach(() => {
  cleanup();
  for (const k of ["webkitSpeechRecognition", "speechSynthesis", "SpeechSynthesisUtterance"]) delete (window as unknown as Record<string, unknown>)[k];
});

describe("voice on the chat page (COMP-12)", () => {
  it("is not offered when the link's builder left it off", async () => {
    info.value = { ...base, voice: false };
    render(<SharePage />);
    await screen.findByLabelText("Your message");
    expect(screen.queryByTestId("share-mic")).toBeNull();
    expect(screen.queryByTestId("share-read-aloud")).toBeNull();
  });

  it("is not offered where the browser cannot recognise speech", async () => {
    delete (window as unknown as Record<string, unknown>).webkitSpeechRecognition;
    render(<SharePage />);
    await screen.findByLabelText("Your message");
    expect(screen.queryByTestId("share-mic")).toBeNull();
    expect(screen.getByTestId("share-read-aloud")).toBeTruthy(); // reading aloud still works
  });

  it("puts what the visitor says after what they typed, for them to send", async () => {
    render(<SharePage />);
    const box = (await screen.findByLabelText("Your message")) as HTMLTextAreaElement;
    fireEvent.change(box, { target: { value: "Hello," } });
    fireEvent.click(screen.getByRole("button", { name: "Speak your message" }));
    const rec = FakeRecognition.last!;
    expect(rec.started && rec.interimResults).toBe(true);
    expect(screen.getByRole("button", { name: "Stop listening" }).getAttribute("aria-pressed")).toBe("true");
    act(() => rec.hear([["what is the", false]]));
    expect(box.value).toBe("Hello, what is the");
    act(() => rec.hear([["what is the weather", true]]));
    act(() => rec.stop());
    expect(box.value).toBe("Hello, what is the weather");
    expect(sendMessage).not.toHaveBeenCalled(); // never sent by itself
    expect(screen.getByRole("button", { name: "Speak your message" })).toBeTruthy();
  });

  it("says why listening failed", async () => {
    render(<SharePage />);
    fireEvent.click(await screen.findByRole("button", { name: "Speak your message" }));
    act(() => FakeRecognition.last!.onerror?.({ error: "not-allowed" }));
    expect(screen.getByTestId("share-voice-error").textContent).toContain("microphone is not allowed");
  });

  it("reads answers aloud only while the visitor has it on, without Markdown or addresses", async () => {
    render(<SharePage />);
    const box = await screen.findByLabelText("Your message");
    fireEvent.change(box, { target: { value: "weather?" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await screen.findByText(/sunny/);
    expect(synth.speak).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Read answers aloud" }));
    fireEvent.change(box, { target: { value: "and tomorrow?" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(synth.speak).toHaveBeenCalledTimes(1));
    expect(spoken[0].text).toBe("It is sunny today, see a link");
  });
});

describe("voice helpers", () => {
  it("find the prefixed API, explain errors and leave out what should not be read", () => {
    expect(recognitionCtor({} as Window)).toBeNull();
    expect(listenError("no-speech")).toContain("Nothing was heard");
    expect(speakable("# Title\n```py\nx=1\n```\n[docs](https://d.example) `ok`")).toBe("Title (code) docs ok");
    expect(speakable("See https://a.example/my_page#top~1 and snake_case")).toBe("See a link and snake case"); // "a link page top 1"
  });
});
