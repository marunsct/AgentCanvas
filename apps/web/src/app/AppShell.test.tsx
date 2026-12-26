// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { isRunOnly, useMe, type Me } from "../api/session";
import { setLocale } from "../i18n";
import { DialogHost } from "../ui/dialog";
import { AppShell } from "./AppShell";

vi.mock("../api/client", () => ({ apiFetch: vi.fn(async () => []) }));

afterEach(cleanup);

const me = (role: Me["role"], permissions?: string[]): Me => ({ id: "u", email: "u@example.com", org_id: "o", role, memberships: { o: role }, permissions });

function shell() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={["/apps"]}><Routes><Route element={<AppShell />}><Route path="/apps" element={<p>apps</p>} /></Route></Routes></MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("the app bar for someone who only runs apps (HELP-6)", () => {
  it("knows who only runs apps", () => {
    expect(isRunOnly(me("user", ["apps.use"]))).toBe(true);
    expect(isRunOnly(me("user"))).toBe(true); // before /me lists permissions: by the role
    expect(isRunOnly(me("viewer", ["apps.use", "workspace.read"]))).toBe(false);
    expect(isRunOnly(me("admin"))).toBe(false);
    expect(isRunOnly(me("viewer", []))).toBe(false); // a custom role without apps either: not shown the apps bar
  });

  it("shows a run-only user Apps and their own menu, no project or builder pages", () => {
    useMe.setState({ me: me("user", ["apps.use"]), loaded: true });
    shell();
    expect(screen.getByTestId("apps-link")).toBeTruthy();
    expect(screen.queryByTestId("workflows-link")).toBeNull();
    expect(screen.queryByTestId("project-switcher")).toBeNull();
    expect(screen.queryByTestId("settings-link")).toBeNull();
    expect(screen.getByTestId("me")).toBeTruthy();
  });

  it("counts what waits for them by name, and asks for nothing else they may not read", async () => {
    const { apiFetch } = await import("../api/client");
    vi.mocked(apiFetch).mockClear();
    vi.mocked(apiFetch).mockImplementation(async (path: string) =>
      (path === "/waiting" ? { items: [{ id: "i", kind: "approval", title: "Refunds" }], next_cursor: null } : []) as never);
    useMe.setState({ me: me("user", ["apps.use"]), loaded: true });
    shell();
    await waitFor(() => expect(screen.getByTestId("waiting-link").textContent).toBe("Waiting for me1"));
    expect(screen.queryByTestId("inbox-link")).toBeNull();
    expect(vi.mocked(apiFetch).mock.calls.map(([path]) => path)).toEqual(["/waiting"]);
    vi.mocked(apiFetch).mockImplementation(async () => [] as never);
  });

  it("gives everyone else Apps beside the other pages", () => {
    useMe.setState({ me: me("builder", ["apps.use", "workspace.read", "workflow.edit"]), loaded: true });
    shell();
    expect(screen.getByTestId("apps-link")).toBeTruthy();
    expect(screen.getByTestId("workflows-link")).toBeTruthy();
    expect(screen.getByTestId("project-switcher")).toBeTruthy();
  });
});

it("fetches again, once the choice is saved, what the server wrote in the old language", async () => {
  useMe.setState({ me: me("builder", ["apps.use", "workspace.read"]), loaded: true });
  const again = vi.spyOn(QueryClient.prototype, "invalidateQueries");
  shell();
  fireEvent.click(screen.getByTestId("me"));
  fireEvent.change(screen.getByTestId("language-switcher"), { target: { value: "de" } });
  await waitFor(() => expect(again).toHaveBeenCalled());
  again.mockRestore();
  await setLocale("en");
});

it("keeps the new project's dialog open, with the reason, when the project could not be made", async () => {
  const { apiFetch } = await import("../api/client");
  vi.mocked(apiFetch).mockImplementation(async (_path: string, init?: { method?: string }) => {
    if (init?.method === "POST") throw new Error("a project named 'Sales' exists already");
    return [] as never;
  });
  useMe.setState({ me: me("builder", ["workspace.read", "workflow.edit"]), loaded: true });
  shell();
  render(<DialogHost />);
  fireEvent.click(screen.getByTestId("project-switcher"));
  fireEvent.click(screen.getByTestId("new-project"));
  const dialog = await screen.findByRole("dialog", { name: "New project" });
  fireEvent.change(within(dialog).getByLabelText("Name"), { target: { value: "Sales" } });
  fireEvent.click(within(dialog).getByRole("button", { name: "Create" }));
  expect((await within(dialog).findByRole("alert")).textContent).toBe("a project named 'Sales' exists already");
  expect((within(dialog).getByLabelText("Name") as HTMLInputElement).value).toBe("Sales"); // to be changed and sent again
  expect((within(dialog).getByRole("button", { name: "Create" }) as HTMLButtonElement).disabled).toBe(false);
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
  vi.mocked(apiFetch).mockImplementation(async () => [] as never);
});

describe("the top bar (N8)", () => {
  it("names every link, with what people use daily first and the rest under More", () => {
    useMe.setState({ me: me("builder", ["apps.use", "workspace.read", "workflow.edit"]), loaded: true });
    shell();
    const nav = screen.getByRole("navigation", { name: "Pages" });
    expect(within(nav).getAllByRole("link").map((l) => l.textContent)).toEqual(["Workflows", "Set up a job", "Apps", "Inbox", "Runs", "Live"]);
    expect(screen.getByTestId("wizards-link").getAttribute("href")).toBe("/wizards");
    fireEvent.click(screen.getByTestId("nav-more"));
    const listed = within(screen.getByRole("menu")).getAllByRole("menuitem");
    // (the first and last are for a narrow window: styles.css hides them while they are in the bar)
    expect(listed.filter((l) => l.className.includes("in-more-more")).map((l) => l.textContent?.trim())).toEqual(["Playground", "Evaluation", "Knowledge", "Tables", "Memory", "Workspace", "Events"]);
    expect(new Set(listed.map((l) => l.getAttribute("data-testid"))).size).toBe(listed.length);
  });

  it("names under More the page shown, whichever pages the window has no room for", async () => {
    useMe.setState({ me: me("builder", ["apps.use", "workspace.read", "workflow.edit"]), loaded: true });
    shell(); // on Apps, which a narrow window lists under More
    const more = screen.getByTestId("nav-more");
    expect(more.textContent).toContain("More: Apps");
    expect(more.parentElement!.className).toContain("here-mid"); // shown only while Apps is not in the bar (styles.css)
    const fs = await import("node:fs" as string); // vitest empties an imported stylesheet
    const css: string = fs.readFileSync("src/styles.css", "utf8");
    for (const place of ["mid", "wide"]) {
      const narrow = css.slice(css.indexOf(`.app-bar .nav-link.nav-${place} { display: none; }`)).split("@media")[0];
      expect(narrow).toContain(`.nav-more.here-${place} .nav-here { display: inline; }`);
    }
  });

  it("offers a viewer neither the wizards nor the playground, which they could not use", () => {
    useMe.setState({ me: me("viewer", ["workspace.read"]), loaded: true });
    shell();
    expect(screen.queryByTestId("wizards-link")).toBeNull();
    fireEvent.click(screen.getByTestId("nav-more"));
    expect(screen.queryByTestId("playground-link")).toBeNull();
    expect(screen.getByTestId("knowledge-link")).toBeTruthy();
  });

  it("works by keyboard: opens on its first item, arrows move, Escape goes back to the button", () => {
    useMe.setState({ me: me("builder", ["workspace.read"]), loaded: true });
    shell();
    const more = screen.getByTestId("nav-more");
    more.focus();
    fireEvent.click(more, { detail: 0 }); // Enter or Space
    const items = within(screen.getByRole("menu")).getAllByRole("menuitem");
    expect(document.activeElement).toBe(items[0]);
    fireEvent.keyDown(items[0], { key: "ArrowDown" });
    expect(document.activeElement).toBe(items[1]);
    fireEvent.keyDown(items[1], { key: "End" });
    expect(document.activeElement).toBe(items[items.length - 1]);
    fireEvent.keyDown(document.activeElement!, { key: "ArrowDown" });
    expect(document.activeElement).toBe(items[0]);
    fireEvent.keyDown(items[0], { key: "Escape" });
    expect(document.activeElement).toBe(more);
    expect(screen.queryByRole("menu")).toBeNull();
  });
});

describe("the operator console's link (OPS-7b)", () => {
  it("is in the person's menu for the service's operators only, whatever their role", () => {
    for (const [who, shown] of [[{ ...me("admin"), operator: false }, false], [{ ...me("user", ["apps.use"]), operator: true }, true]] as const) {
      useMe.setState({ me: who, loaded: true });
      shell();
      fireEvent.click(screen.getByTestId("me"));
      expect(Boolean(screen.queryByTestId("operator-link"))).toBe(shown);
      if (shown) expect(screen.getByTestId("operator-link").getAttribute("href")).toBe("/operator");
      cleanup();
    }
  });
});
