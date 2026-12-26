// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("../api/session", () => ({ useCan: () => true }));
vi.mock("../ui/dialog", () => ({ toast: vi.fn(), confirmDialog: vi.fn(async () => true) }));
vi.mock("../api/client", () => ({
  apiFetch: vi.fn(async (path: string, init?: { method?: string }) => (init?.method ? {} : path.endsWith("/secrets") ? [{ name: "OLD_KEY" }] : [])),
}));

const { SecretsSettings } = await import("./SecretsSettings");

afterEach(cleanup);

describe("Settings › Secrets", () => {
  it("saving or deleting a key refreshes every list of models, which depends on the keys", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const invalidated = vi.spyOn(qc, "invalidateQueries");
    render(<QueryClientProvider client={qc}><SecretsSettings /></QueryClientProvider>);
    fireEvent.change(screen.getByLabelText("secret name"), { target: { value: "ANTHROPIC_API_KEY" } });
    fireEvent.change(screen.getByLabelText("secret value"), { target: { value: "sk-ant-x" } });
    fireEvent.click(screen.getByRole("button", { name: "Save secret" }));
    const keys = () => invalidated.mock.calls.map(([f]) => ((f?.queryKey ?? []) as string[])[0]);
    await waitFor(() => expect(keys()).toEqual(expect.arrayContaining(["secrets", "chat-models", "embedding-models", "copilot-models", "model-health", "setup"])));
    invalidated.mockClear();
    fireEvent.click(await screen.findByLabelText("delete secret OLD_KEY"));
    await waitFor(() => expect(keys()).toContain("chat-models"));
  });

  it("sets an environment's own value, shown beside the value for every environment", async () => {
    const { apiFetch } = await import("../api/client");
    const fetch = vi.mocked(apiFetch);
    fetch.mockImplementation(async (path: string, init?: { method?: string }) =>
      init?.method ? {} : path === "/org/settings" ? { offered_environments: ["dev", "prod"] }
        : [{ name: "API_TOKEN", environment: null }, { name: "API_TOKEN", environment: "prod" }]);
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={qc}><SecretsSettings /></QueryClientProvider>);
    expect(await screen.findByLabelText("delete secret API_TOKEN in prod")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "set its own: secret API_TOKEN in dev" }));
    expect((screen.getByLabelText("secret environment") as HTMLSelectElement).value).toBe("dev");
    fireEvent.change(screen.getByLabelText("secret value"), { target: { value: "tok-dev-1" } });
    fireEvent.click(screen.getByRole("button", { name: "Save secret" }));
    await waitFor(() => expect(fetch).toHaveBeenCalledWith("/projects/prj_default/secrets/API_TOKEN?environment=dev", { method: "PUT", json: { value: "tok-dev-1" } }));
    // the next secret is not dev's without anybody choosing it
    await waitFor(() => expect((screen.getByLabelText("secret environment") as HTMLSelectElement).value).toBe(""));
  });

  it("saves a reference instead of a value, shows it and marks a secret due for rotation", async () => {
    const { apiFetch } = await import("../api/client");
    const fetch = vi.mocked(apiFetch);
    fetch.mockImplementation(async (path: string, init?: { method?: string }) =>
      init?.method ? {} : path === "/org/settings" ? { offered_environments: [] }
        : [{ name: "CRM_TOKEN", environment: null, reference: "vault://secret/crm#token", reference_error: "Vault answered 403 (permission denied)" },
           { name: "OLD_KEY", environment: null, rotation_due: true, rotation_due_at: "2026-01-01T00:00:00Z" }]);
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={qc}><SecretsSettings /></QueryClientProvider>);
    expect((await screen.findByText("vault://secret/crm#token")).tagName).toBe("CODE");
    expect(screen.getByRole("status").textContent).toContain("403");
    expect(screen.getByTestId("rotate-OLD_KEY").textContent).toBe("rotate");
    fireEvent.change(screen.getByLabelText("secret name"), { target: { value: "DB_PASSWORD" } });
    fireEvent.change(screen.getByLabelText("secret source"), { target: { value: "reference" } });
    fireEvent.change(screen.getByLabelText("secret reference"), { target: { value: " awssm://eu-west-1/prod/db#password " } });
    fireEvent.change(screen.getByLabelText("rotate after days"), { target: { value: "30" } });
    fireEvent.click(screen.getByRole("button", { name: "Save secret" }));
    await waitFor(() => expect(fetch).toHaveBeenCalledWith("/projects/prj_default/secrets/DB_PASSWORD", {
      method: "PUT", json: { reference: "awssm://eu-west-1/prod/db#password", rotate_after_days: 30 },
    }));
  });
});
