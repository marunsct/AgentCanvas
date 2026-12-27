// @vitest-environment jsdom
/** N6: what a manager approves reads as text and fields, never as JSON; an untouched value is not sent back at all,
 * and an edited one keeps its type. */
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DecisionCard } from "./DecisionCard";
import { fieldLabel, toNumber, withLineEnds } from "./value";

afterEach(cleanup);

function card(value: unknown, kind = "approval") {
  const onDecide = vi.fn();
  render(<DecisionCard intr={{ id: "i1", kind, payload: kind === "approval" ? { value } : value }} onDecide={onDecide} />);
  return onDecide;
}
const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const shown = () => screen.getByTestId("decision-value");
const type = (el: HTMLElement, value: string) => fireEvent.change(el, { target: { value } });
const box = (name: string) => screen.getByRole<HTMLTextAreaElement>("textbox", { name });

const REQUEST = "**Who:** Sam Lee (sam@example.com)\n**What for:** a second monitor\n**Cost:** 180 EUR";

describe("what is asked", () => {
  it("shows text with its line breaks and Markdown, without quotes, \\n or asterisks", () => {
    card(REQUEST);
    expect(shown().textContent).toBe("Who: Sam Lee (sam@example.com)What for: a second monitorCost: 180 EUR");
    expect(shown().querySelectorAll("br")).toHaveLength(2);
    expect([...shown().querySelectorAll("strong")].map((b) => b.textContent)).toEqual(["Who:", "What for:", "Cost:"]);
    expect(screen.queryByRole("textbox")).toBeNull(); // read first; Edit opens the editor
  });

  it("shows an object as labelled fields, and lists, numbers and yes/no as such", () => {
    card({ cost_eur: 180, dueDate: "3 May", urgent: true, items: ["monitor", "cable"], who: { name: "Sam" }, note: null });
    const labels = [...shown().querySelectorAll("dt")].map((e) => e.textContent);
    expect(labels).toEqual(["Cost eur", "Due date", "Urgent", "Items", "Who", "Name", "Note"]);
    expect([...shown().querySelectorAll("li")].map((e) => e.textContent)).toEqual(["monitor", "cable"]);
    expect(shown().textContent).toContain("180");
    expect(shown().textContent).toContain("Yes");
    expect(shown().textContent).not.toMatch(/[{}"]/);
  });

  it.each([[1, "1"], [0, "0"], [false, "No"], [["a", 2], "a2"], [null, "Nothing to show"], ["", "Nothing to show"], [undefined, "Nothing to show"]])(
    "shows %j as %s", (value, text) => { card(value); expect(shown().textContent).toBe(text); });

  it("shows the fields to judge it by, which are read, not decided", () => {
    const onDecide = vi.fn();
    const payload = { value: "Dear customer", about: { customer_message: "My brakes **squeak**", order: null } };
    render(<DecisionCard intr={{ id: "i1", kind: "approval", payload }} onDecide={onDecide} />);
    const about = screen.getByRole("region", { name: "For you to read" });
    expect(about.textContent).toBe("Customer messageMy brakes squeak"); // an empty field is left out
    press("Edit");
    expect(screen.getAllByRole("textbox")).toHaveLength(1);
    press("Approve");
    expect(onDecide).toHaveBeenCalledWith({ approved: true });
  });

  it("runs nothing a text holds: HTML is text, a script link is no link, a web link opens as elsewhere", () => {
    card('<img src=x onerror="alert(1)"><script>alert(1)</script> [pay](javascript:alert(1)) [terms](https://example.com/t)');
    expect(shown().querySelector("img, script")).toBeNull();
    expect(shown().textContent).toContain('<img src=x onerror="alert(1)">');
    const links = [...shown().querySelectorAll("a")];
    expect(links.map((a) => [a.getAttribute("href"), a.target, a.rel])).toEqual([["https://example.com/t", "_blank", "noopener noreferrer"]]);
  });

  it("shows a tool's arguments and a question the same way", () => {
    card({ action_requests: [{ name: "send_email", args: { to: "sam@example.com", body: "Hi\nSam" } }] }, "tool_approval");
    expect(shown().textContent).toBe("Tosam@example.comBodyHiSam");
    cleanup();
    card({ kind: "input", canvas_node_id: "n_1", prompt: "**Which** size?\nS or M" }, "input");
    expect(screen.getByRole("group").textContent).toContain("Which size?");
    expect(screen.getByRole("group").textContent).not.toContain("canvas_node_id");
  });
});

describe("what is sent back", () => {
  it.each([[REQUEST], ["a\r\nb "], ['{"a": 1}'], ["42"], [42], [1.5], [{ a: 1, b: ["x"] }], [[1, 2]], [null], [true]])(
    "sends no value for an untouched %j, opened in the editor or not", (value) => {
      const direct = card(value);
      press("Approve");
      expect(direct).toHaveBeenCalledWith({ approved: true }); // the server keeps its own, byte for byte
      cleanup();
      const opened = card(value);
      press("Edit");
      press("Approve");
      expect(opened).toHaveBeenCalledWith({ approved: true });
    });

  it("edits text as text, whatever it looks like", () => {
    const sent = card('{"a": 1}');
    press("Edit");
    expect(box("value to approve").value).toBe('{"a": 1}');
    expect(screen.queryByRole("button", { name: /JSON/ })).toBeNull();
    type(box("value to approve"), "42");
    press("Approve with edits");
    expect(sent).toHaveBeenCalledWith({ approved: true, value: "42" });
  });

  it("sends nothing after an edit is typed back, or undone", () => {
    const sent = card("one\r\ntwo");
    press("Edit");
    type(box("value to approve"), "one\ntwo!");
    type(box("value to approve"), "one\ntwo");
    press("Approve");
    expect(sent).toHaveBeenLastCalledWith({ approved: true });
    type(box("value to approve"), "other");
    press("Undo edits");
    expect(shown().textContent).toContain("one");
    press("Approve");
    expect(sent).toHaveBeenLastCalledWith({ approved: true });
  });

  it("edits an object field by field, each keeping its type", () => {
    const sent = card({ cost: 180, who: "Sam", urgent: false, items: ["a", "7"], more: { days: 2 } });
    press("Edit");
    type(box("Cost"), "abc");
    expect(screen.getByRole("alert").textContent).toContain("Enter a number");
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Approve with edits" }).disabled).toBe(true);
    type(box("Cost"), "150.5");
    type(box("Who"), "12");
    fireEvent.click(screen.getByRole("checkbox", { name: "Urgent" }));
    type(box("Items 2"), "8");
    type(within(screen.getByRole("group", { name: "More" })).getByRole("textbox"), "3");
    press("Approve with edits");
    expect(sent).toHaveBeenCalledWith({ approved: true, value: { cost: 150.5, who: "12", urgent: true, items: ["a", "8"], more: { days: 3 } } });
  });

  it("offers JSON only as an advanced choice, and waits until it is valid", () => {
    const sent = card({ a: 1 });
    press("Edit");
    press("Edit as JSON (advanced)");
    const json = box("value to approve as JSON");
    type(json, "{");
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Approve with edits" }).disabled).toBe(true);
    type(json, '{"a": 1, "b": null}');
    press("Back to the fields");
    press("Approve with edits");
    expect(sent).toHaveBeenCalledWith({ approved: true, value: { a: 1, b: null } });
  });

  it.each(["1.50", "null", '"quoted"', "12345678901234567890", "[draft]", " yes "])("sends the answer %j to a question as it was typed", (text) => {
    const sent = card({ kind: "input", prompt: "Which?" }, "input");
    type(box("answer"), text);
    fireEvent.submit(box("answer").form!); // Enter
    expect(sent).toHaveBeenCalledWith(text);
  });

  it("sends a JSON object or list as one, as the box offers", () => {
    const sent = card({ kind: "input", prompt: "Which?" }, "input");
    type(box("answer"), '{"size": "M"}');
    press("Send answer");
    expect(sent).toHaveBeenCalledWith({ size: "M" });
  });

  it("shows a connector's question as its form, says who asks, and can leave it unanswered", () => {
    const onDecide = vi.fn();
    const schema = { type: "object", properties: { seat: { type: "integer", title: "Seat" } }, required: ["seat"] };
    render(<DecisionCard onDecide={onDecide} intr={{ id: "i", kind: "input", payload: {
      kind: "input", prompt: "Which seat?", asked_by: "book", can_decline: true, response_schema: schema } }} />);
    expect(screen.getByText("Asked by the tool “book”")).toBeTruthy();
    expect(screen.queryByTestId("decision-value")).toBeNull();
    fireEvent.change(screen.getByLabelText(/Seat/), { target: { value: "7" } });
    fireEvent.submit(screen.getByLabelText(/Seat/).closest("form")!);
    expect(onDecide).toHaveBeenLastCalledWith({ seat: 7 });
    fireEvent.click(screen.getByRole("button", { name: "Do not answer" }));
    expect(onDecide).toHaveBeenLastCalledWith({ action: "decline" });
  });

  it("sends no empty answer", () => {
    const sent = card({ kind: "input", prompt: "Which?" }, "input");
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Send answer" }).disabled).toBe(true);
    fireEvent.submit(box("answer").form!);
    expect(sent).not.toHaveBeenCalled();
  });

  it("sends only the edited tool call as edited", () => {
    const calls = [{ name: "pay", args: { amount: 5 } }, { name: "mail", args: { to: "x" } }];
    const sent = card({ action_requests: calls }, "tool_approval");
    press("Edit the arguments of pay");
    type(box("Amount"), "4");
    press("Approve with edits");
    expect(sent).toHaveBeenCalledWith({ decisions: [{ type: "edit", edited_action: { name: "pay", args: { amount: 4 } } }, { type: "approve" }] });
  });
});

it("keeps the line ends a text had, reads numbers strictly and names fields in words", () => {
  expect(withLineEnds("a\nb\nc", "a\r\nb")).toBe("a\r\nb\r\nc");
  expect(["", " ", "0x10", "1e999", "1,5"].map((x) => typeof toNumber(x))).toEqual(Array(5).fill("symbol"));
  expect(["-1.5", "1e3", " 7 "].map(toNumber)).toEqual([-1.5, 1000, 7]);
  expect(["cost_eur", "dueDate", "Order No", "VAT", "_"].map(fieldLabel)).toEqual(["Cost eur", "Due date", "Order No", "VAT", "_"]);
});
