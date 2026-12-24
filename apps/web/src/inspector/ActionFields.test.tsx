// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { FieldProps, WidgetProps } from "@rjsf/utils";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("../api/client", () => ({
  ApiError: class extends Error {},
  apiFetch: vi.fn(async (path: string) => path.endsWith("/tables") ? [{ id: "tbl_1", name: "Leads", rows: 3, columns: [] }] : [
    { id: "acn_1", name: "Support mailbox", kind: "smtp", kind_label: "E-mail (SMTP server)", steps: ["action.email"], status: "ok", needs: null, config: {} },
    { id: "acn_2", name: "Tickets", kind: "http_auth", kind_label: "Web API sign-in", steps: ["action.http"], status: "failed", needs: null, config: {} },
  ]),
}));
vi.mock("../editor/store", () => ({
  useEditor: (pick: (s: unknown) => unknown) => pick({ wf: { state: { channels: [{ name: "reply" }, { name: "tags" }] } } }),
}));

const { ActionConnectionWidget, DataTableWidget, KeyValuesField, fromRows, toRows } = await import("./ActionFields");

afterEach(cleanup);

const wrap = (ui: React.ReactNode) => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter>{ui}</MemoryRouter></QueryClientProvider>);

describe("a step's connection", () => {
  it("offers only the connections this kind of step can use, and says what none means", async () => {
    const onChange = vi.fn();
    wrap(<ActionConnectionWidget {...({ id: "c", value: "", onChange, formContext: { nodeType: "action.email" } } as unknown as WidgetProps)} />);
    const select = await screen.findByRole("combobox") as HTMLSelectElement;
    await screen.findByText(/Support mailbox/);
    expect([...select.options].map((o) => o.textContent)).toEqual(["— the server's mail server —", "Support mailbox (E-mail (SMTP server))"]);
    fireEvent.change(select, { target: { value: "Support mailbox" } });
    expect(onChange).toHaveBeenCalledWith("Support mailbox");
  });

  it("keeps a name no usable connection has, marked", async () => {
    wrap(<ActionConnectionWidget {...({ id: "c", value: "Tickets", onChange: vi.fn(), formContext: { nodeType: "action.email" } } as unknown as WidgetProps)} />);
    expect(await screen.findByText("Tickets (not a connection this step can use)")).toBeTruthy();
  });
});

describe("fields to send", () => {
  const field = (formData: unknown, onChange = vi.fn()) => {
    wrap(<KeyValuesField {...({ formData, onChange, fieldPathId: { $id: "b", path: ["body"] }, schema: { title: "Fields to send" } } as unknown as FieldProps)} />);
    return onChange;
  };

  it("builds the body from rows of a name and a value, without JSON", () => {
    const onChange = field({ title: "Hello" });
    fireEvent.change(screen.getByLabelText("value 1"), { target: { value: "Hi {{ state.reply }}" } });
    expect(onChange).toHaveBeenLastCalledWith({ title: "Hi {{ state.reply }}" }, ["body"]);
    fireEvent.click(screen.getByRole("button", { name: "Add a field" }));
    expect(onChange).toHaveBeenLastCalledWith({ title: "Hi {{ state.reply }}" }, ["body"]); // no name yet: not sent
    fireEvent.change(screen.getByLabelText("name 2"), { target: { value: "labels" } });
    fireEvent.change(screen.getByLabelText("data field for labels"), { target: { value: "tags" } });
    expect(onChange).toHaveBeenLastCalledWith({ title: "Hi {{ state.reply }}", labels: "{{ state.tags }}" }, ["body"]);
    fireEvent.click(screen.getByRole("button", { name: "remove title" }));
    expect(onChange).toHaveBeenLastCalledWith({ labels: "{{ state.tags }}" }, ["body"]);
  });

  it("fills data fields for Set values: names are data fields to pick, values text or a data field (HELP-10)", () => {
    const onChange = vi.fn();
    wrap(<KeyValuesField {...({ formData: { summary: "Ticket: {{ state.reply }}" }, onChange, fieldPathId: { $id: "v", path: ["values"] },
      schema: { title: "Values", propertyNames: { pattern: "^[a-z][a-z0-9_]*$" } } } as unknown as FieldProps)} />);
    expect(screen.getByRole("columnheader", { name: "Data field" })).toBeTruthy();
    const name = screen.getByLabelText("name 1") as HTMLInputElement;
    expect([...(name.list?.options ?? [])].map((o) => o.value)).toEqual(["reply", "tags"]);
    fireEvent.click(screen.getByRole("button", { name: "Add a data field" }));
    fireEvent.change(screen.getByLabelText("name 2"), { target: { value: "tags" } });
    fireEvent.change(screen.getByLabelText("value 2"), { target: { value: "urgent" } });
    expect(onChange).toHaveBeenLastCalledWith({ summary: "Ticket: {{ state.reply }}", tags: "urgent" }, ["values"]);
  });

  it("shows a whole data field as picked", () => {
    field({ labels: "{{ state.tags }}" });
    expect((screen.getByLabelText("data field for labels") as HTMLSelectElement).value).toBe("tags");
  });

  it("reads and writes the object in order", () => {
    expect(toRows({ a: "1", b: 2 })).toEqual([{ name: "a", value: "1" }, { name: "b", value: "2" }]);
    expect(fromRows([{ name: " a ", value: "1" }, { name: "", value: "x" }])).toEqual({ a: "1" });
    expect(fromRows([])).toBeUndefined();
  });
});

describe("an Add row step's table", () => {
  it("offers the project's tables and takes a new name", async () => {
    const onChange = vi.fn();
    const { container } = wrap(<DataTableWidget {...({ id: "t", value: "Prospects", onChange } as unknown as WidgetProps)} />);
    await screen.findByText("A new table: the first row a live run adds makes it.");
    expect([...container.querySelectorAll("datalist option")].map((o) => (o as HTMLOptionElement).value)).toEqual(["Leads"]);
    fireEvent.change(screen.getByPlaceholderText("Leads"), { target: { value: "Leads" } });
    expect(onChange).toHaveBeenCalledWith("Leads");
  });
});
