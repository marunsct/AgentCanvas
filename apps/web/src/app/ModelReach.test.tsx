// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, expect, it, vi } from "vitest";
import { setLocale } from "../i18n";

const use = { workflow_id: "wf_1", workflow_name: "Triage", deployment_id: "dep_1", environment: "prod", semver: "1.0.0", model: "ollama:a", follows: false, current: false };
let reach: unknown;
vi.mock("../api/client", () => ({ apiFetch: vi.fn(async () => reach) }));

const { ModelReach } = await import("./ModelReach");
afterEach(async () => { cleanup(); await setLocale("en"); });
const show = () => render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><ModelReach /></MemoryRouter></QueryClientProvider>);

it("says what a change of the project's model reaches and lists the workflows to publish again", async () => {
  reach = { model: "ollama:b", drafts: 2, deployments: [use,
    { ...use, deployment_id: "dep_2", workflow_name: "Current", model: "ollama:b", current: true },
    { ...use, deployment_id: "dep_3", workflow_name: "Older", model: null, follows: true, current: true }] };
  show();
  expect((await screen.findByTestId("model-reach")).textContent).toContain("the drafts of the 2 workflows");
  expect(screen.getByTestId("model-publish-again").textContent).toBe("Triage, prod (v1.0.0) runs ollama:a");
  expect(screen.getByRole("link", { name: "Triage" }).getAttribute("href")).toBe("/workflows/wf_1?publish=api");
  expect(screen.getByTestId("model-follows").textContent).toBe("Older, prod (v1.0.0)");
});

it("offers nothing when every published version runs the project's model, in German too", async () => {
  reach = { model: "ollama:a", drafts: 0, deployments: [{ ...use, current: true }] };
  await setLocale("de");
  show();
  expect((await screen.findByTestId("model-reach")).textContent).toContain("Kein Workflow folgt dem Modell des Projekts.");
  expect(screen.queryByTestId("model-publish-again")).toBeNull();
  expect(screen.queryByTestId("model-follows")).toBeNull();
});
