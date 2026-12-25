// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { EncryptionKeyOut as Key } from "../api/generated";

const SERVER: Key = {
  kind: "server", key: null, wrapped_by: "local:abc", available: true, error: null, cipher: "AES-256-GCM",
  kinds: ["aws", "gcp", "azure", "vault"], created_at: null, rotated_at: null,
};
let state: Key = { ...SERVER };
const calls: { path: string; method?: string; json?: unknown }[] = [];
vi.mock("../api/client", () => ({
  apiFetch: vi.fn(async (path: string, init?: { method?: string; json?: { key: string } }) => {
    calls.push({ path, method: init?.method, json: init?.json });
    if (init?.method === "PUT" && init.json) state = { ...state, kind: "aws" as Key["kind"], key: init.json.key };
    if (init?.method === "DELETE") state = { ...SERVER };
    return state;
  }),
}));
let admin = true;
vi.mock("../api/session", () => ({ useCanOrg: () => admin }));
vi.mock("../ui/dialog", () => ({ toast: () => {}, confirmDialog: async () => true }));

const { OrgEncryptionKey, keyLine } = await import("./OrgEncryptionKey");

function show() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><OrgEncryptionKey /></QueryClientProvider>);
}

afterEach(() => { cleanup(); calls.length = 0; admin = true; state = { ...SERVER }; });

describe("OrgEncryptionKey (SEC-7a)", () => {
  it("says which key wraps the data key", () => {
    expect(keyLine(SERVER)).toBe("Secrets are encrypted with AES-256-GCM under a data key wrapped by the server's master key.");
    expect(keyLine({ ...SERVER, kind: "azure" as Key["kind"] })).toContain("the organisation's own key (Azure Key Vault)");
  });

  it("lets an admin use the organisation's own key, wrap again and go back", async () => {
    show();
    const input = await screen.findByTestId("encryption-key-input");
    fireEvent.change(input, { target: { value: " aws:arn:aws:kms:eu-west-1:1:key/k " } });
    await act(async () => { fireEvent.click(screen.getByText("Use this key")); });
    expect(calls.at(-1)).toEqual({ path: "/org/encryption-key", method: "PUT", json: { key: "aws:arn:aws:kms:eu-west-1:1:key/k" } });
    expect(await screen.findByText("aws:arn:aws:kms:eu-west-1:1:key/k")).toBeTruthy();
    await act(async () => { fireEvent.click(screen.getByText("Wrap again")); });
    expect(calls.at(-1)).toMatchObject({ path: "/org/encryption-key/rewrap", method: "POST" });
    await act(async () => { fireEvent.click(screen.getByText("Use the server's key")); });
    expect(calls.at(-1)).toMatchObject({ path: "/org/encryption-key", method: "DELETE" });
  });

  it("warns when the data key cannot be unwrapped, and others only read", async () => {
    admin = false;
    state = { ...SERVER, kind: "aws" as Key["kind"], available: false, error: "has its access been revoked?" };
    show();
    expect((await screen.findByTestId("encryption-key-unavailable")).textContent).toContain("revoked");
    expect(screen.queryByTestId("encryption-key-input")).toBeNull();
    expect(screen.queryByText("Wrap again")).toBeNull();
  });

  it("says so when the server allows no own keys", async () => {
    state = { ...SERVER, kinds: [] };
    show();
    expect(await screen.findByText("This server does not let organisations use a key of their own.")).toBeTruthy();
  });
});
