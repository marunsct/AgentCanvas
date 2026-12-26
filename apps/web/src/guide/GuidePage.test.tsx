// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("../api/client", () => ({
  apiFetch: vi.fn(async (path: string) => {
    if (path === "/guide") return [{ page: "deploy", title: "Deploy and operate" }, { page: "models", title: "Models and API keys" }, { page: "new-page", title: "A new page" }];
    if (path.startsWith("/guide/search?q=zzz")) return [];
    if (path.startsWith("/guide/search")) return [{ page: "deploy", title: "Deploy and operate", section: "Rotating `AGENTCANVAS_SECRET_KEY`" }];
    return { page: "deploy", title: "Deploy and operate", markdown: "# Deploy and operate" };
  }),
}));
const { GuidePage, guideLink } = await import("./GuidePage");

afterEach(cleanup);

const show = () => render(
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MemoryRouter initialEntries={["/guide/deploy"]}><Routes><Route path="/guide/:page" element={<GuidePage />} /></Routes></MemoryRouter>
  </QueryClientProvider>,
);

describe("the guide in the app", () => {
  it("lists its pages by what they are for, and one no group names last", async () => {
    window.scrollTo = vi.fn();
    show();
    expect((await screen.findByRole("group", { name: "Operate a server" })).textContent).toContain("Deploy and operate");
    expect(screen.getByRole("group", { name: "Build and run" }).textContent).toContain("Models and API keys");
    expect(screen.getByRole("group", { name: "More" }).textContent).toContain("A new page");
    expect(screen.queryByRole("group", { name: "Ship" })).toBeNull(); // none of its pages is there
    expect(document.title).toBe("Deploy and operate · AgentCanvas");
  });

  it("keeps its pages behind a button in a narrow window, and closes them once one is picked", async () => {
    window.scrollTo = vi.fn();
    show();
    const button = await screen.findByRole("button", { name: /Guide › Deploy and operate/ });
    const list = document.getElementById(button.getAttribute("aria-controls")!)!;
    expect(button.nextElementSibling).toBe(list); // the style that hides it needs the button before it
    expect(list.classList.contains("open")).toBe(false);
    fireEvent.click(button);
    expect([list.classList.contains("open"), button.getAttribute("aria-expanded")]).toEqual([true, "true"]);
    fireEvent.click(await screen.findByRole("link", { name: "Models and API keys" }));
    await waitFor(() => expect(list.classList.contains("open")).toBe(false));
  });

  it("finds a section by words, and says so when there is none", async () => {
    show();
    const box = await screen.findByLabelText("search the guide");
    fireEvent.change(box, { target: { value: "rotate" } });
    const hit = await screen.findByRole("link", { name: /Rotating/ });
    expect(hit.getAttribute("href")).toBe("/guide/deploy#rotating-agentcanvas_secret_key");
    expect(hit.querySelector("code")?.textContent).toBe("AGENTCANVAS_SECRET_KEY");
    fireEvent.change(box, { target: { value: "zzz" } });
    expect(await screen.findByText("Nothing in the guide matches “zzz”.")).toBeTruthy();
  });

  it("opens what the app does not have on the documentation site", () => {
    const site = "https://marunsct.github.io/AgentCanvas";
    expect(guideLink("deploy.md#tls")).toBe("/guide/deploy#tls");
    expect(guideLink("connectors/slack.md")).toBe(`${site}/user-guide/connectors/slack/`);
    expect(guideLink("api-reference/index.md")).toBe(`${site}/user-guide/api-reference/`);
    expect(guideLink("../trust/index.md")).toBe(`${site}/trust/`);
    expect(guideLink("../developer/README.md#a-b")).toBe(`${site}/developer/#a-b`);
    expect(guideLink("https://example.com/a.md")).toBe("https://example.com/a.md");
    expect(guideLink("#here")).toBe("#here");
  });
});
