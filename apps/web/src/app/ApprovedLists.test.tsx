// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

const admin = vi.hoisted(() => ({ is: true }));
const apiFetch = vi.hoisted(() => vi.fn());
vi.mock("../api/client", () => ({ ApiError: class extends Error {}, apiFetch }));
vi.mock("../api/session", () => ({ canOrg: () => admin.is }));
vi.mock("../ui/dialog", () => ({ toast: vi.fn() }));

const { ApprovedLists, entries } = await import("./ApprovedLists");

afterEach(() => { cleanup(); apiFetch.mockReset(); admin.is = true; });

const SAVED = { models: ["anthropic:*"], connectors: [], mode: "block", gallery: ["github", "slack"] };

function renderIt() {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><ApprovedLists /></QueryClientProvider>);
}

describe("Settings › Policies › Approved models and connectors", () => {
  it("reads one entry a line, without blanks or repeats", () => {
    expect(entries(" Anthropic:* \n\nopenai:gpt-5, anthropic:*")).toEqual(["anthropic:*", "openai:gpt-5"]);
  });

  it("shows the lists and saves them with the mode", async () => {
    apiFetch.mockResolvedValue(SAVED);
    renderIt();
    const models = (await screen.findByRole("textbox", { name: "approved models" })) as HTMLTextAreaElement;
    expect(models.value).toBe("anthropic:*");
    fireEvent.change(screen.getByRole("textbox", { name: "approved connectors" }), { target: { value: "github\n*.example.com" } });
    fireEvent.change(screen.getByRole("combobox", { name: "when a run uses something not approved" }), { target: { value: "warn" } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save lists" })); });
    expect(apiFetch).toHaveBeenLastCalledWith("/org/run-policy", {
      method: "PUT", json: { models: ["anthropic:*"], connectors: ["github", "*.example.com"], mode: "warn" },
    });
  });

  it("keeps the Python packages list only when the server installs approved packages", async () => {
    apiFetch.mockResolvedValue({ ...SAVED, python_packages: ["requests"], packages_mode: "allowlist" });
    renderIt();
    const packages = (await screen.findByRole("textbox", { name: "approved python packages" })) as HTMLTextAreaElement;
    expect(packages.value).toBe("requests");
    fireEvent.change(packages, { target: { value: "requests\nNumPy==2.1.0" } });
    await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Save lists" })); });
    expect(apiFetch).toHaveBeenLastCalledWith("/org/run-policy", {
      method: "PUT",
      json: { models: ["anthropic:*"], connectors: [], mode: "block", python_packages: ["requests", "numpy==2.1.0"] },
    });
    cleanup();
    apiFetch.mockResolvedValue({ ...SAVED, python_packages: [], packages_mode: "off" });
    renderIt();
    await screen.findByRole("textbox", { name: "approved models" });
    expect(screen.queryByRole("textbox", { name: "approved python packages" })).toBeNull();
  });

  it("is read-only for members who are not admins", async () => {
    admin.is = false;
    apiFetch.mockResolvedValue(SAVED);
    renderIt();
    expect(((await screen.findByRole("textbox", { name: "approved models" })) as HTMLTextAreaElement).disabled).toBe(true);
    expect(screen.queryByRole("button", { name: "Save lists" })).toBeNull();
  });
});
