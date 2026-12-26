import { expect, test as base } from "@playwright/test";

// Every journey fails when the page breaks the Content-Security-Policy (S12): under the production policy in CI
// that catches a library that starts to need eval or inline script.
export const test = base.extend<{ cspGuard: void }>({
  cspGuard: [
    async ({ page }, use) => {
      // the beginner guide opens by itself on a first visit; journeys start as returning users (help.spec.ts covers it)
      await page.addInitScript(() => { try { localStorage.setItem("agentcanvas.helpSeen", "1"); } catch { /* ignore */ } });
      const violations: string[] = [];
      page.on("console", (m) => {
        if (/Content Security Policy|Refused to (evaluate|execute|load)/i.test(m.text())) violations.push(m.text());
      });
      await use();
      expect(violations, "Content-Security-Policy violations").toEqual([]);
    },
    { auto: true },
  ],
});

export { expect };

/** Answer the app's own dialog (ui/dialog.tsx): type `text` into its field when it has one, then confirm. */
export async function answerDialog(page: import("@playwright/test").Page, text?: string): Promise<void> {
  const dialog = page.getByTestId("dialog");
  await expect(dialog).toBeVisible();
  if (text !== undefined) await dialog.getByRole("textbox").fill(text);
  await dialog.locator("button.confirm").click();
  await expect(dialog).toHaveCount(0);
}

/** Go to a page through the top bar's More menu (app/AppShell.tsx). */
export async function openMore(page: import("@playwright/test").Page, testId: string): Promise<void> {
  await page.getByTestId("nav-more").click();
  await page.getByTestId(testId).click();
}

/** Open the editor's Publish drawer (release/PublishDrawer.tsx) on one of its tabs. */
export async function openPublish(
  page: import("@playwright/test").Page, tab: "Publish & API" | "Share & embed" | "Triggers & schedules" | "Export" = "Publish & API",
): Promise<void> {
  const drawer = page.getByTestId("publish-drawer");
  if (!(await drawer.isVisible())) await page.getByTestId("publish-button").click();
  await drawer.getByRole("tab", { name: tab }).click();
}

/** Every section of the Settings page (settings/SettingsPage.tsx), for sweeps that visit every page. */
export const SETTINGS = ["general", "models", "copilot", "secrets", "sandbox", "observability", "organisation", "members", "policies", "audit", "server", "appearance", "shortcuts"].map((s) => `/settings/${s}`);

/** The pages a business user works in, for the accessibility scans: the wizards, apps, what is live, and the settings
 * that connect to something or say who is told. */
export const BUSINESS = ["/wizards", "/wizards/approve_requests", "/wizards/support_inbox", "/apps", "/live",
  ...["action-connections", "connectors", "connections", "notifications", "your-notices"].map((s) => `/settings/${s}`)];

/** The Run tab's input as JSON (the "run input" box): the tab shows a form by default, JSON one click away. */
export async function runInput(page: import("@playwright/test").Page): Promise<import("@playwright/test").Locator> {
  await page.getByRole("radiogroup", { name: "input mode" }).getByRole("radio", { name: "JSON" }).click();
  return page.getByLabel("run input");
}

/** The finished run's output (the Run panel's Output block) as an object, once the run has finished. Tests assert on its
 * shape (which fields are there, that a step answered at all), never on what a model said: that changes with the
 * model, and the same journeys must pass against a real one. */
export async function runOutput(page: import("@playwright/test").Page, timeout = 15_000): Promise<Record<string, unknown>> {
  const out = page.getByTestId("run-output");
  await expect(out).toBeVisible({ timeout });
  await expect(page.getByRole("alert").filter({ hasText: /\S/ }), "the run ended with an error").toHaveCount(0);
  return JSON.parse((await page.getByTestId("run-output-json").textContent()) ?? "{}"); // under "As JSON"
}

/** The run went on after a tool call was approved and finished with the agent's own answer as the last message,
 * whatever its words: the demo model's and a real one's both pass. */
export async function agentAnswered(page: import("@playwright/test").Page, timeout = 30_000): Promise<void> {
  await expect(async () => {
    const out = JSON.parse((await page.getByTestId("run-output-json").textContent({ timeout: 1_000 })) ?? "{}");
    const last = (Array.isArray(out.messages) ? out.messages : []).at(-1);
    expect(last?.type ?? last?.role, `the run ended without the agent's answer: ${JSON.stringify(out)}`).toMatch(/^(ai|assistant)$/);
    expect(String(last?.content ?? "").trim(), "the agent's answer is empty").not.toBe("");
  }).toPass({ timeout });
  await expect(page.getByRole("alert").filter({ hasText: /\S/ }), "the run ended with an error").toHaveCount(0);
}

/** A workflow with one step (`out = "Hello {{ state.who }}"`), so it can be run; a new workflow has no steps and is refused. */
export async function runnableWorkflow(api: import("@playwright/test").APIRequestContext, name: string): Promise<{ id: string; name: string }> {
  const wf = await (await api.post("/api/v1/projects/prj_default/workflows", { data: { name } })).json();
  const ir = {
    ...wf.ir, state: { channels: [{ name: "who" }, { name: "out" }] },
    nodes: [{ id: "n_g", type: "core.set", name: "greet", config: { values: { out: "Hello {{ state.who }}" } } }],
    edges: [
      { id: "e1", kind: "flow", source: { node: "START" }, target: { node: "n_g" } },
      { id: "e2", kind: "flow", source: { node: "n_g" }, target: { node: "END" } },
    ],
  };
  expect((await api.put(`/api/v1/workflows/${wf.id}`, { data: { ir }, headers: { "If-Match": "1" } })).ok()).toBeTruthy();
  return wf;
}

/** Past the "Set up a model first" prompt when it shows: the e2e server's fake models answer without one. */
async function pastModelGate(scope: import("@playwright/test").Locator, go: import("@playwright/test").Locator): Promise<void> {
  const anyway = scope.getByTestId("model-gate-anyway");
  await expect(go.or(anyway).first()).toBeVisible();
  if (await anyway.isVisible()) await anyway.click();
}

/** "Use this template" in an open template preview (a card click or Enter opens it). */
export async function confirmTemplate(page: import("@playwright/test").Page): Promise<void> {
  const preview = page.getByTestId("template-preview");
  const use = preview.getByTestId("use-template");
  await pastModelGate(preview, use);
  await use.click();
}

/** A new workflow from a gallery template on the home page: its card opens a preview, then "Use this template". */
export async function fromTemplate(page: import("@playwright/test").Page, id: string): Promise<void> {
  await page.getByTestId(`template-${id}`).click();
  await confirmTemplate(page);
}

/** The guided build from the home page, past the "Set up a model first" prompt when it shows. */
export async function startGuidedBuild(page: import("@playwright/test").Page): Promise<void> {
  await page.getByTestId("start-tour").click();
  const gate = page.getByTestId("tour-model-gate");
  await expect(page.getByTestId("tutor").or(gate).first()).toBeVisible();
  if (await gate.isVisible()) await gate.getByTestId("model-gate-anyway").click();
}

/** A run that waits for the signed-in person by name (dev@localhost), so that Waiting for me has something in it. */
export async function waitsForMe(api: import("@playwright/test").APIRequestContext, name: string, step = "Approve the refund"): Promise<{ id: string }> {
  const wf = await (await api.post("/api/v1/projects/prj_default/workflows", { data: { name } })).json();
  const ir = {
    ...wf.ir, state: { channels: [{ name: "ask" }, { name: "decision" }] },
    nodes: [{ id: "n_ok", type: "core.approval", name: "check", label: step, config: { show: "ask", output: "decision", approvers: { people: ["dev@localhost"] } } }],
    edges: [
      { id: "e1", kind: "flow", source: { node: "START" }, target: { node: "n_ok" } },
      { id: "e2", kind: "flow", source: { node: "n_ok" }, target: { node: "END" } },
    ],
  };
  const put = await api.put(`/api/v1/workflows/${wf.id}`, { data: { ir }, headers: { "If-Match": "1" } });
  expect(put.ok(), await put.text()).toBeTruthy();
  const run = await api.post(`/api/v1/workflows/${wf.id}/runs/stream`, { data: { input: { ask: "Refund 80 EUR to Sam Lee for the broken lamp" } } });
  expect(run.ok(), await run.text()).toBeTruthy();
  return wf;
}
