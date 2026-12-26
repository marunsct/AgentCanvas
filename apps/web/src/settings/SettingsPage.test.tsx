// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { AppShell } from "../app/AppShell";
import { useMe, type Role } from "../api/session";
import { t } from "../i18n";
import { SECTIONS, SettingsPage } from "./SettingsPage";

// what a section's first request answers: its own shape where a section reads one, otherwise an empty list (a
// section that read [] as an object crashed only when its request finished inside the test's act: on CI, not here)
const CAPS = { own: {}, organisation: {}, day: { spent_usd: 0 }, month: { spent_usd: 0 } };
beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn(async (url: RequestInfo | URL) => {
    const body = String(url).endsWith("/spending-caps") ? CAPS : [];
    return new Response(JSON.stringify(body), { headers: { "content-type": "application/json" } });
  }));
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

function as(role: Role) {
  useMe.setState({ me: { id: "usr_x", email: "pat@example.com", org_id: "org_x", role, memberships: { org_x: role } }, loaded: true });
}

function at(path: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route element={<AppShell />}>
            <Route path="/settings/:section?" element={<SettingsPage />} />
            <Route path="/" element={<p>home</p>} />
          </Route>
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Settings", () => {
  it("lists only their own sections for someone who only runs apps", async () => {
    as("user");
    await act(async () => { at("/settings/secrets"); }); // a builder's section by its address: their first one
    expect(screen.queryByTestId("settings-section-secrets")).toBeNull();
    const own = SECTIONS.filter((s) => s.group === "You").map((s) => `settings-${s.id}`);
    const listed = SECTIONS.map((s) => `settings-${s.id}`).filter((id) => screen.queryByTestId(id));
    expect(listed).toEqual(own);
  });

  it("lists the audit log for admins only, and opens the first section when none is named", async () => {
    as("admin");
    await act(async () => { at("/settings"); });
    expect(screen.getByTestId("settings-section-general")).toBeTruthy();
    expect(screen.getByTestId("settings-audit")).toBeTruthy();
    cleanup();
    as("viewer");
    await act(async () => { at("/settings/audit"); }); // a section the role cannot read: back to the first one
    expect(screen.queryByTestId("settings-audit")).toBeNull();
    expect(screen.getByTestId("settings-section-general")).toBeTruthy();
  });

  it("shows a project's admin its Spending section, and not the organisation's (E-10)", async () => {
    useMe.setState({
      me: { id: "usr_x", email: "pat@example.com", org_id: "org_x", role: "viewer", memberships: { org_x: "viewer" }, project_role: "admin" },
      loaded: true,
    });
    await act(async () => { at("/settings/project-spending"); });
    expect(await screen.findByLabelText("Cap a day (USD)")).toBeTruthy(); // its caps arrived and the form drew them
    expect(screen.getByTestId("settings-section-project-spending")).toBeTruthy();
    expect(screen.getByTestId("settings-project-members")).toBeTruthy();
    expect(screen.queryByTestId("settings-spending")).toBeNull();
    expect(screen.queryByTestId("settings-audit")).toBeNull();
    cleanup();
    as("viewer");
    await act(async () => { at("/settings/project-spending"); });
    expect(screen.queryByTestId("settings-project-spending")).toBeNull();
  });

  it("finds a section by its name or its group, and opens the list from a button on a phone", async () => {
    as("admin");
    await act(async () => { at("/settings/general"); });
    fireEvent.change(screen.getByRole("searchbox", { name: "Find a setting" }), { target: { value: "spend" } });
    expect(within(screen.getByRole("navigation", { name: "Settings sections" })).getAllByRole("link").map((l) => l.textContent)).toEqual(["Spending", "Spending"]);
    fireEvent.change(screen.getByRole("searchbox", { name: "Find a setting" }), { target: { value: "zzz" } });
    expect(screen.getByText("No section has that name.")).toBeTruthy();
    fireEvent.change(screen.getByRole("searchbox", { name: "Find a setting" }), { target: { value: "" } });

    const menu = screen.getByRole("button", { name: /Project › General/ });
    expect(menu.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(menu);
    expect(menu.getAttribute("aria-expanded")).toBe("true");
    await act(async () => { fireEvent.click(screen.getByTestId("settings-shortcuts")); });
    expect(screen.getByRole("button", { name: /Keyboard shortcuts/ }).getAttribute("aria-expanded")).toBe("false");
  });

  it("names no two pages alike that connect to something, and says on each what the others are for (N8)", async () => {
    as("admin");
    await act(async () => { at("/settings/action-connections"); });
    const names = SECTIONS.map((s) => t(s.label));
    expect(names.filter((n) => /connect|sign-in|webhook/i.test(n))).toEqual(["Mailboxes and webhooks", "Business connectors", "Event webhooks", "My app sign-ins"]);
    for (const group of ["Project", "Organisation", "You"]) { // a name is found once under its heading
      const own = SECTIONS.filter((s) => s.group === group).map((s) => t(s.label));
      expect(new Set(own).size).toBe(own.length);
    }
    expect(await screen.findByRole("heading", { name: "Mailboxes and webhooks" })).toBeTruthy();
    expect(within(screen.getByTestId("which-page")).getByRole("link", { name: "Business connectors" }).getAttribute("href")).toBe("/settings/connectors");
    for (const [path, name] of [["connectors", "Business connectors"], ["connections", "My app sign-ins"]]) { // the addresses stay
      cleanup();
      await act(async () => { at(`/settings/${path}`); });
      expect(await screen.findByRole("heading", { name })).toBeTruthy();
    }
  });

  it("offers a new project by the organisation role, whatever the role in this project (E-10)", async () => {
    useMe.setState({
      me: { id: "usr_x", email: "", org_id: "org_x", role: "viewer", memberships: { org_x: "viewer" }, project_role: "builder" },
      loaded: true,
    });
    await act(async () => { at("/"); });
    expect(screen.getByTestId("wizards-link")).toBeTruthy(); // a builder here
    await act(async () => { fireEvent.click(screen.getByTestId("project-switcher")); });
    expect(screen.queryByTestId("new-project")).toBeNull();
  });

  it("is reached from the top bar, which shows a viewer no Playground", async () => {
    as("viewer");
    await act(async () => { at("/settings/appearance"); });
    expect(screen.getByTestId("settings-link").className).toContain("active");
    expect(screen.queryByTestId("wizards-link")).toBeNull();
    fireEvent.click(screen.getByTestId("nav-more"));
    expect(screen.queryByTestId("playground-link")).toBeNull();
    expect(screen.getByRole("radiogroup", { name: "Colour theme" })).toBeTruthy();
    expect([...(screen.getByTestId("settings-language") as HTMLSelectElement).options].map((o) => o.textContent)).toEqual(["English", "Deutsch"]);
    cleanup();
    as("builder");
    await act(async () => { at("/"); });
    fireEvent.click(screen.getByTestId("nav-more"));
    expect(screen.getByTestId("playground-link")).toBeTruthy();
  });

  it("keeps the browser from filling a saved password into a new secret", async () => {
    as("builder");
    await act(async () => { at("/settings/secrets"); });
    // "off" is ignored for password fields: browsers filled in the person's own password
    expect(screen.getByLabelText("secret value").getAttribute("autocomplete")).toBe("new-password");
    expect(screen.getByLabelText("secret name").getAttribute("autocomplete")).toBe("off");
  });
});
