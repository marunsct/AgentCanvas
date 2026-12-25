// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ShareEvent, ShareInfo } from "./share";
import { ShareForm } from "./ShareForm";

const sent: unknown[] = [];
let script: ShareEvent[] = [];
vi.mock("./share", async (original) => ({
  ...(await original<typeof import("./share")>()),
  sendForm: vi.fn(async (_token: string, input: unknown, on: (e: ShareEvent) => void) => { sent.push(input); for (const e of script) on(e); }),
  uploadShareFile: vi.fn(),
}));

afterEach(() => { cleanup(); sent.length = 0; sessionStorage.clear(); });

const info: ShareInfo = {
  title: "Greeter", greeting: "Tell me who.", suggestions: [], input: { field: "who" }, mode: "form", submit_label: "Greet",
  form: { fields: [{ name: "who", type: { type: "string" }, io: "inout", primary: true }], sample: {} },
  ai_notice: "You are chatting with an AI assistant.",
};

describe("a form app's share link (HELP-6)", () => {
  it("sends the form and shows the result its app shows, with the AI notice", async () => {
    script = [
      { type: "RUN_STARTED", runId: "r1", threadId: "t1" },
      { type: "RUN_FINISHED", runId: "r1", threadId: "t1", status: "success", answer: "Hello Ada", interrupts: [],
        result: [{ field: "out", label: "Greeting", kind: "text", value: "Hello Ada" as never }] },
    ];
    render(<ShareForm token="sh_x" info={info} embed={false} />);
    expect(screen.getByTestId("share-ai-notice").textContent).toContain("AI");
    fireEvent.change(screen.getByLabelText("who"), { target: { value: "Ada" } });
    await act(async () => { fireEvent.click(screen.getByText("Greet")); });
    await waitFor(() => expect(screen.getByTestId("app-result").textContent).toContain("Hello Ada"));
    expect(sent).toEqual([{ who: "Ada" }]);
    expect(screen.queryByRole("button", { name: "Copy" })).toBeTruthy();
  });

  it("says an approval waits rather than showing a result", async () => {
    script = [{ type: "RUN_FINISHED", runId: "r1", threadId: "t1", status: "interrupted", answer: "", result: [],
      interrupts: [{ id: "i1", kind: "approval", question: "Do you approve?" }] }];
    render(<ShareForm token="sh_x" info={info} embed={false} />);
    await act(async () => { fireEvent.click(screen.getByText("Greet")); });
    expect(await screen.findByText("Do you approve?")).toBeTruthy();
    expect(screen.queryByTestId("app-result")).toBeNull();
  });
});
