// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { readable, RunOutput } from "./RunOutput";

afterEach(cleanup);

describe("a run's output", () => {
  it("is shown to be read, with Copy, and as JSON one click away", async () => {
    const writeText = vi.fn(async () => {});
    vi.stubGlobal("navigator", { clipboard: { writeText } });
    const email = "**Subject:** Your order\n\nDear Ada,\nit is on its way.";
    render(<RunOutput output={{ draft: email, notes: "" }} />);
    const field = screen.getByRole("region", { name: "draft" });
    expect(field.querySelector("strong")?.textContent).toBe("Subject:");
    expect(field.querySelectorAll("br")).toHaveLength(1); // it was one line of escaped JSON
    expect(screen.queryByRole("region", { name: "notes" })).toBeNull(); // empty: in the JSON only
    fireEvent.click(screen.getByRole("button", { name: "Copy draft" }));
    expect(writeText).toHaveBeenCalledWith(email); // as written, not as shown
    expect(JSON.parse(screen.getByTestId("run-output-json").textContent ?? "")).toEqual({ draft: email, notes: "" });
    vi.unstubAllGlobals();
  });

  it("shows a conversation by its last answer", () => {
    expect(readable([{ type: "human", content: "hi" }, { type: "ai", content: "Hello!" }, { type: "tool", content: "ok" }])).toBe("Hello!");
    expect(readable([{ type: "ai", content: [{ type: "text", text: "In parts" }] }])).toBe("In parts");
    expect(readable(["a", "b"])).toEqual(["a", "b"]);
  });
});
