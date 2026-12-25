// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { FieldMapper, pathOf, templateFor } from "./FieldMapper";

afterEach(cleanup);

describe("templateFor (HELP-3)", () => {
  it("writes a path the server reads back with its type", () => {
    expect(templateFor(["customer", "name"])).toBe("{{ body.customer.name }}");
    expect(templateFor(["lines", 0, "unit-price"])).toBe('{{ body.lines[0]["unit-price"] }}');
    // `body.items` is a dict's method in Jinja: the key goes in brackets
    expect(templateFor(["items", 1])).toBe('{{ body["items"][1] }}');
    expect(templateFor([])).toBe("{{ body }}");
    expect(pathOf(templateFor(["a b", 2]))).toBe('body["a b"][2]');
    expect(pathOf("Hello {{ body.name }}")).toBeNull(); // a hand-written template is not one path
  });
});

describe("FieldMapper (HELP-3)", () => {
  const sample = { customer: { name: "Ada", orders: 3 }, items: [{ sku: "A-1" }] };

  it("fills the chosen input field from the value clicked, and saves templates", async () => {
    const onSave = vi.fn();
    render(<FieldMapper sample={sample} fields={["who", "count"]} mapping={null} onSave={onSave} />);
    fireEvent.click(screen.getByTestId("pick-body.customer.name"));
    fireEvent.change(screen.getByLabelText("input field to fill"), { target: { value: "count" } });
    fireEvent.click(screen.getByTestId("pick-body.customer.orders"));
    expect(screen.getByLabelText("mapped fields").textContent).toContain("who ← body.customer.name");
    fireEvent.click(screen.getByRole("button", { name: "Save mapping" }));
    expect(onSave).toHaveBeenCalledWith({ who: "{{ body.customer.name }}", count: "{{ body.customer.orders }}" });
  });

  it("maps a field the workflow does not list yet, and unmaps one", () => {
    const onSave = vi.fn();
    render(<FieldMapper sample={sample} fields={[]} mapping={{ old: "{{ body.customer.name }}" }} onSave={onSave} />);
    fireEvent.change(screen.getByLabelText("input field to fill"), { target: { value: "__other" } });
    fireEvent.click(screen.getByTestId("pick-body.customer.orders"));
    expect(screen.getByRole("alert").textContent).toContain("Choose the input field");
    fireEvent.change(screen.getByLabelText("field name"), { target: { value: "sku" } });
    expect(screen.getByRole("button", { name: "collapse items" })).toBeTruthy(); // two levels start open
    fireEvent.click(screen.getByRole("button", { name: "expand 0" }));
    fireEvent.click(screen.getByTestId('pick-body["items"][0].sku'));
    fireEvent.click(screen.getByRole("button", { name: "unmap old" }));
    fireEvent.click(screen.getByRole("button", { name: "Save mapping" }));
    expect(onSave).toHaveBeenCalledWith({ sku: '{{ body["items"][0].sku }}' });
  });

  it("edits the mapping as text when a click cannot say it, and refuses what is not a mapping", () => {
    const onSave = vi.fn();
    render(<FieldMapper sample={sample} fields={["who"]} mapping={null} onSave={onSave} />);
    fireEvent.click(screen.getByRole("button", { name: "Edit as text" }));
    const text = screen.getByLabelText("mapping as text");
    fireEvent.change(text, { target: { value: "[1, 2]" } });
    fireEvent.click(screen.getByRole("button", { name: "Save mapping" }));
    expect(onSave).not.toHaveBeenCalled();
    expect(screen.getByRole("alert").textContent).toContain("Not a mapping");
    fireEvent.change(text, { target: { value: '{"who": "Dear {{ body.customer.name }}"}' } });
    fireEvent.click(screen.getByRole("button", { name: "Save mapping" }));
    expect(onSave).toHaveBeenCalledWith({ who: "Dear {{ body.customer.name }}" });
  });

  it("saves no mapping (the whole delivery is the input) when nothing is mapped", () => {
    const onSave = vi.fn();
    render(<FieldMapper sample={sample} fields={["who"]} mapping={{ who: "{{ body.customer.name }}" }} onSave={onSave} />);
    fireEvent.click(screen.getByRole("button", { name: "unmap who" }));
    fireEvent.click(screen.getByRole("button", { name: "Save mapping" }));
    expect(onSave).toHaveBeenCalledWith(null);
  });
});
