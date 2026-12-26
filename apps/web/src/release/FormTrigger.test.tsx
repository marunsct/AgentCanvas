// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const calls: [string, unknown][] = [];
vi.mock("../api/client", () => ({
  API_BASE: "/api/v1",
  apiFetch: vi.fn(async (path: string, init?: { json?: unknown }) => { calls.push([path, init?.json]); return {}; }),
}));
vi.mock("../ui/dialog", () => ({ confirmDialog: vi.fn(async () => true), toast: vi.fn() }));

const { NewFormTrigger, FormRow, configOf, draftFor, draftOf } = await import("./FormTrigger");
const { normalize } = await import("../ir/model");
const { inputFields } = await import("../run/inputForm");

afterEach(() => { cleanup(); calls.length = 0; });

const wf = normalize({
  id: "wf_form", name: "Leads", state: { channels: [
    { name: "who", type: { type: "string" }, io: "in" }, { name: "company", type: { type: "string" }, io: "in" },
    { name: "out", type: { type: "string" }, io: "out" },
  ] }, nodes: [], edges: [],
});

describe("form triggers (HELP-4)", () => {
  it("asks for the main input fields by default, named for people", () => {
    const d = draftFor(wf);
    expect(d.title).toBe("Leads");
    expect(d.fields).toEqual(["who", "company"]);
    const cfg = configOf({ ...d, fields: ["company", "who"], labels: { who: " Your name ", company: "", out: "x" } }, inputFields(wf));
    expect(cfg).toMatchObject({ fields: ["who", "company"], labels: { who: "Your name" }, submit_label: "Send" });
    expect(draftOf({ title: "T", fields: ["who"], labels: { who: "Name" } }, wf)).toMatchObject({ title: "T", fields: ["who"], labels: { who: "Name" } });
  });

  it("is made from ticks and labels", async () => {
    const onCreate = vi.fn(async () => true);
    render(<NewFormTrigger onCreate={onCreate} wf={wf} />);
    fireEvent.click(screen.getByRole("button", { name: /\+ Form/ }));
    fireEvent.change(screen.getByLabelText("form title"), { target: { value: "Get in touch" } });
    fireEvent.click(screen.getByLabelText("ask for company"));
    fireEvent.change(screen.getByLabelText("label for who"), { target: { value: "Your name" } });
    fireEvent.click(screen.getByRole("button", { name: "Make the form" }));
    await waitFor(() => expect(onCreate).toHaveBeenCalledWith(expect.objectContaining({
      title: "Get in touch", fields: ["who"], labels: { who: "Your name" },
    })));
    fireEvent.click(screen.getByRole("button", { name: /\+ Form/ }));
    fireEvent.click(screen.getByLabelText("ask for who"));
    fireEvent.click(screen.getByLabelText("ask for company"));
    expect((screen.getByRole("button", { name: "Make the form" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("has a line under a field written for the visitor, never the builder's note by surprise", async () => {
    const noted = normalize({ ...wf, state: { channels: [{ name: "who", type: { type: "string" }, io: "in", description: "Who asks" }] } });
    expect(configOf({ ...draftFor(noted), help: { who: " As on your badge ", out: "x" } }, inputFields(noted))).toMatchObject({ help: { who: "As on your badge" } });
    expect(configOf(draftFor(noted), inputFields(noted)).help).toEqual({}); // a new form shows no description
    expect(draftOf({ title: "Old" }, noted).help).toEqual({ who: "Who asks" }); // an older one does: here to reword
    expect(draftOf({ title: "New", help: {} }, noted).help).toEqual({});
    const onCreate = vi.fn(async () => true);
    render(<NewFormTrigger onCreate={onCreate} wf={noted} />);
    fireEvent.click(screen.getByRole("button", { name: /\+ Form/ }));
    fireEvent.change(screen.getByLabelText("line under who"), { target: { value: "Your full name" } });
    fireEvent.change(screen.getByLabelText("answer to who"), { target: { value: "line" } });
    fireEvent.click(screen.getByLabelText("who must be filled in"));
    fireEvent.click(screen.getByRole("button", { name: "Make the form" }));
    await waitFor(() => expect(onCreate).toHaveBeenCalledWith(expect.objectContaining({ help: { who: "Your full name" }, inputs: { who: "line" }, required: ["who"] })));
    expect(configOf(draftOf({ title: "Old" }, noted), inputFields(noted)).required).toEqual([]); // an older form asks as before
  });

  it("asks for files too, and keeps a file field when the form is saved again", async () => {
    const claim = normalize({ ...wf, state: { channels: [
      { name: "who", type: { type: "string" }, io: "in" }, { name: "receipt", type: { type: "object", format: "file" }, io: "in" },
    ] } });
    expect(draftFor(claim).fields).toEqual(["who", "receipt"]);
    const t = { id: "tr_f", kind: "form", enabled: true, config: { title: "Claim", fields: ["who", "receipt"], labels: { receipt: "Photo of the receipt" } }, form_url: "/f/fm_abc" } as never;
    render(<FormRow t={t} act={async (c) => { await c(); }} onShown={() => {}} wf={claim} />);
    fireEvent.click(screen.getByRole("button", { name: "Edit the form" }));
    expect((screen.getByLabelText("ask for receipt") as HTMLInputElement).checked).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls[0]?.[1]).toMatchObject({ config: { fields: ["who", "receipt"], labels: { receipt: "Photo of the receipt" } } }));
  });

  it("gives the visitor a status page only when asked to, and shows there only what is ticked", async () => {
    expect(configOf(draftFor(wf), inputFields(wf))).toMatchObject({ status_page: false, status_fields: [] });
    expect(draftOf({ title: "Old" }, wf)).toMatchObject({ status_page: false, status_fields: [] }); // an older form
    const onCreate = vi.fn(async () => true);
    render(<NewFormTrigger onCreate={onCreate} wf={wf} />);
    fireEvent.click(screen.getByRole("button", { name: /\+ Form/ }));
    expect(screen.queryByTestId("form-status-fields")).toBeNull();
    fireEvent.click(screen.getByLabelText("Give the visitor a page that says how it went"));
    const shown = screen.getByTestId("form-status-fields");
    expect([...shown.querySelectorAll("code")].map((c) => c.textContent)).toEqual(["out"]); // outputs only
    fireEvent.click(shown.querySelector("input")!);
    fireEvent.click(screen.getByRole("button", { name: "Make the form" }));
    await waitFor(() => expect(onCreate).toHaveBeenCalledWith(expect.objectContaining({ status_page: true, status_fields: ["out"] })));
  });

  it("shows the link to copy and open, and makes a new one", async () => {
    const t = { id: "tr_f", kind: "form", enabled: true, config: { title: "Get in touch" }, form_url: "/f/fm_abc" } as never;
    render(<FormRow t={t} act={async (c) => { await c(); }} onShown={() => {}} wf={wf} />);
    expect(screen.getByTestId("form-link").textContent).toBe(`${location.origin}/f/fm_abc`);
    expect(screen.getByRole("link", { name: "Open" }).getAttribute("href")).toBe("/f/fm_abc");
    fireEvent.click(screen.getByRole("button", { name: "New link" }));
    await waitFor(() => expect(calls).toContainEqual(["/triggers/tr_f", { rotate_secret: true }]));
  });

  it("does not show the link to people who may not share it", () => {
    const t = { id: "tr_f", kind: "form", enabled: true, config: {}, form_url: null } as never;
    render(<FormRow t={t} act={async () => {}} onShown={() => {}} wf={wf} />);
    expect(screen.queryByTestId("form-link")).toBeNull();
  });
});
