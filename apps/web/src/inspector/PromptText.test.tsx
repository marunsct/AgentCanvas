// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { pillLabel, promptParts, PromptText } from "./PromptText";

afterEach(cleanup);

const FIELDS = [{ name: "ticket", description: "The customer's message" }, { name: "report" }];

describe("a prompt in plain words (HELP-10)", () => {
  it("cuts the text into words, data fields and other template code", () => {
    expect(promptParts("Reply to {{ state.ticket }} now")).toEqual([
      { text: "Reply to " }, { field: "ticket", path: [], raw: "{{ state.ticket }}" }, { text: " now" }]);
    const [, headline, , last] = promptParts("A {{state.report.headline}} B {{ state.messages[-1].content }}");
    expect(pillLabel(headline as { field: string; path: string[] })).toBe("report › headline");
    expect(pillLabel(last as { field: string; path: string[] })).toBe("messages › last › content");
    expect(promptParts("{% for p in state.passages %}{{ p.text }}{% endfor %}").map((p) => Object.keys(p)[0]))
      .toEqual(["code", "code", "code"]);
    expect(promptParts("no data")).toEqual([{ text: "no data" }]);
  });

  it("shows each data field as a named pill, marking one the workflow does not have", () => {
    render(<PromptText id="p" value="Sort {{ state.ticket }} for {{ state.team }}" onChange={vi.fn()} fields={FIELDS} />);
    const preview = screen.getByTestId("prompt-preview");
    expect(preview.textContent).toBe("Sort ticket for team");
    expect(preview.querySelector(".pill.unknown")?.textContent).toBe("team");
  });

  it("Insert data lists the data fields with what they hold and puts one where the cursor is", () => {
    function Host() {
      const [v, setV] = useState("Hello ");
      return <PromptText id="p" value={v} onChange={setV} fields={FIELDS} />;
    }
    render(<Host />);
    const box = screen.getByRole("textbox") as HTMLTextAreaElement;
    box.setSelectionRange(6, 6);
    fireEvent.click(screen.getByRole("button", { name: "Insert data ▾" }));
    const item = screen.getByRole("menuitem", { name: /ticket/ });
    expect(item.textContent).toContain("The customer's message");
    fireEvent.click(item);
    expect(box.value).toBe("Hello {{ state.ticket }}");
    expect(screen.queryByRole("menu")).toBeNull();
    expect(screen.getByTestId("prompt-preview").textContent).toBe("Hello ticket");
  });

  it("has no preview for plain text, and no menu when read-only", () => {
    render(<PromptText id="p" value="Just text" onChange={vi.fn()} fields={FIELDS} disabled />);
    expect(screen.queryByTestId("prompt-preview")).toBeNull();
    expect(screen.queryByRole("button", { name: /Insert data/ })).toBeNull();
  });
});
