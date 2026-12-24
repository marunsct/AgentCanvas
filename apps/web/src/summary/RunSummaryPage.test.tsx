// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { RunSummaryOut } from "../api/generated";
import { Summary } from "./RunSummaryPage";
import { gone, loadPublic, tokenFromPath } from "./summary";

vi.mock("../api/client", () => ({ apiFetch: vi.fn() }));
vi.mock("../app/AuthGate", () => ({ AuthGate: ({ children }: { children: unknown }) => children }));

afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

// values are any JSON; the generated type calls that an object
const page = {
  title: "Greeter", status: "success", started_at: "2026-12-24T10:00:00Z", ended_at: "2026-12-24T10:00:05Z",
  expires_at: "2027-01-23T10:00:00Z", hidden: 2, ai_notice: "Made by AI: check it before you rely on it.",
  input: [{ field: "who", label: "Who", value: "Ada" }],
  result: [{ field: "out", label: "Greeting", kind: "text", value: "Hello Ada" }],
  steps: [{ step: 1, text: "Step 1: greet ran. greet wrote out." }],
  approvals: [{ step: "Check", kind: "approval", outcome: "approved", decided_by: "Ana" }],
} as unknown as RunSummaryOut;

describe("run summary page", () => {
  it("reads the token from /r/<token> only", () => {
    expect(tokenFromPath("/r/rsum_abcdefgh123")).toBe("rsum_abcdefgh123");
    expect(tokenFromPath("/r/rsum_abcdefgh123/")).toBe("rsum_abcdefgh123");
    expect(tokenFromPath("/r/a b")).toBe("");
    expect(tokenFromPath("/s/rsum_abcdefgh123")).toBe("");
  });

  it("asks to sign in for an organisation's link and says a gone link is gone", async () => {
    const fetch = vi.fn(async () => new Response("{}", { status: 401 }));
    vi.stubGlobal("fetch", fetch);
    expect(await loadPublic("rsum_x")).toBe("sign-in");
    expect((fetch.mock.calls[0] as unknown[])[1]).toEqual({ credentials: "omit" });  // no cookie on the public read
    vi.stubGlobal("fetch", vi.fn(async () => new Response("{}", { status: 404 })));
    await expect(loadPublic("rsum_x")).rejects.toThrow(gone());
  });

  it("shows the input, the result, the approvals and the steps, and says what it left out", () => {
    render(<Summary s={page} />);
    const main = screen.getByTestId("run-summary");
    expect(main.textContent).toContain("Finished");
    expect(main.textContent).toContain("Ada");
    expect(main.textContent).toContain("Hello Ada");
    expect(main.textContent).toContain("Check: Approved by Ana");
    expect(main.textContent).toContain("greet ran. greet wrote out.");
    expect(main.textContent).not.toContain("Step 1:");
    expect(main.textContent).toContain("2 fields are left out of this summary.");
    expect(screen.getByTestId("summary-ai-notice").textContent).toContain("Made by AI");
    expect(screen.getByRole("button", { name: "Print" })).toBeTruthy();
    expect(document.title).toBe("Greeter: run summary");
  });
});
