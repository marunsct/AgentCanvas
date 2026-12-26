// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AppSettingsOut, DeploymentOut } from "../api/generated";
import { AppSection } from "./AppSection";

const server: { app: AppSettingsOut; puts: Record<string, unknown>[]; refuse?: string } = { app: {} as AppSettingsOut, puts: [] };
vi.mock("../api/client", () => ({
  apiFetch: vi.fn(async (_path: string, init?: { method?: string; json?: Record<string, unknown> }) => {
    if (init?.method === "PUT" && server.refuse) throw new Error(server.refuse);
    if (init?.method === "PUT") {
      server.puts.push(init.json ?? {});
      server.app = { ...server.app, ...init.json } as AppSettingsOut;
    }
    return server.app;
  }),
}));

afterEach(() => { cleanup(); server.puts = []; server.refuse = undefined; });

const deployment = { id: "d1", environment: "prod" } as DeploymentOut;

function section() {
  server.app = {
    deployment_id: "d1", environment: "prod", enabled: false, title: "Greeter", description: "", icon: "", category: "",
    mode: "form", audience: "org", output_layout: [], submit_label: "", path: "/apps/d1", outputs: ["out", "who"], can_chat: true,
    form: { fields: [{ name: "who", type: { type: "string" }, io: "inout", primary: true }], sample: {}, attachments: null },
  };
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><AppSection deployment={deployment} /></QueryClientProvider>);
}

describe("AppSection (HELP-6)", () => {
  it("switches the app on and shows its address", async () => {
    section();
    const on = await screen.findByTestId("app-d1-enabled") as HTMLInputElement;
    await act(async () => { fireEvent.click(on); });
    await waitFor(() => expect(server.puts).toEqual([{ enabled: true }]));
    expect((await screen.findByTestId("app-d1-link")).getAttribute("href")).toBe("/apps/d1");
  });

  it("saves the gallery text and the output fields the result shows", async () => {
    section();
    fireEvent.change(await screen.findByLabelText("Name"), { target: { value: "Say hi" } });
    fireEvent.click(screen.getByLabelText("out"));
    fireEvent.change(screen.getByLabelText("out label"), { target: { value: "Greeting" } });
    fireEvent.change(screen.getByLabelText("out shown as"), { target: { value: "markdown" } });
    await act(async () => { fireEvent.click(screen.getByText("Save")); });
    await waitFor(() => expect(server.puts.length).toBe(1));
    expect(server.puts[0]).toMatchObject({ title: "Say hi", output_layout: [{ field: "out", label: "Greeting", kind: "markdown" }] });
  });

  it("does not keep saying Saved after a save that failed", async () => {
    section();
    const save = await screen.findByText("Save");
    await act(async () => { fireEvent.click(save); });
    expect(screen.getByRole("status").textContent).toContain("Saved");
    server.refuse = "too long";
    await act(async () => { fireEvent.click(save); });
    const said = await screen.findByRole("alert");
    expect(said.textContent).toBe("too long");
    expect(save.compareDocumentPosition(said) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("previews the form people fill in, with a button that does nothing", async () => {
    section();
    const preview = await screen.findByTestId("app-d1-preview");
    expect(preview.textContent).toContain("who");
    expect((screen.getByTestId("app-d1-preview-form-submit") as HTMLButtonElement).disabled).toBe(true);
  });

  it("offers a chat only when the workflow can take a message", async () => {
    section();
    server.app = { ...server.app, can_chat: false };
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    cleanup();
    render(<QueryClientProvider client={qc}><AppSection deployment={deployment} /></QueryClientProvider>);
    const chat = (await screen.findByText(/a chat/)).querySelector("input") as HTMLInputElement;
    expect(chat.disabled).toBe(true);
  });
});
