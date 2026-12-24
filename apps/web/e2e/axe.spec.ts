import AxeBuilder from "@axe-core/playwright";
import type { Page } from "@playwright/test";
import { BUSINESS, expect, fromTemplate, runnableWorkflow, SETTINGS, test } from "./fixtures";

// An automated accessibility scan (axe-core, WCAG 2.1 A and AA) of every page. It finds what a machine can: names,
// roles, contrast, landmarks, duplicate ids. Whether the product is pleasant with a screen reader is for a person.

const problems: string[] = [];

async function scan(page: Page, where: string) {
  await page.waitForLoadState("load");
  await page.waitForTimeout(800); // placeholders appear a moment after load, and pulse (their contrast changes)
  await expect(page.locator(".skeleton")).toHaveCount(0, { timeout: 10_000 });
  await page.waitForTimeout(300);
  const result = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"]).analyze();
  for (const v of result.violations) {
    problems.push(`${where}: ${v.id} (${v.impact}): ${v.help} - ${v.nodes.slice(0, 3).map((n) => n.target.join(" ")).join(" | ")}`);
  }
}

test.beforeEach(() => { problems.length = 0; });

test("the pages outside the editor have no machine-detectable accessibility problems", async ({ page }) => {
  for (const path of ["/", "/workspace", "/inbox", "/memory", "/events", "/playground", "/knowledge", "/runs", ...SETTINGS]) {
    await page.goto(path);
    await scan(page, path);
  }
  expect(problems).toEqual([]);
});

test("the pages a business user works in have none, on a laptop and on a phone", async ({ page }) => {
  test.setTimeout(180_000); // some thirty scans
  const wf = await runnableWorkflow(page.request, `Axe app ${Date.now()}`);
  const pub = await (await page.request.post(`/api/v1/workflows/${wf.id}/publish`, { data: {} })).json();
  expect((await page.request.put(`/api/v1/deployments/${pub.deployment.id}/app`, { data: { enabled: true } })).ok()).toBeTruthy();
  const form = await page.request.post(`/api/v1/workflows/${wf.id}/triggers`, { data: { kind: "form", config: { title: "Ask", fields: ["who"] } } });
  expect(form.ok(), await form.text()).toBeTruthy();
  const paths = [...BUSINESS, `/apps/${pub.deployment.id}`, (await form.json()).form_url as string];
  for (const path of paths) {
    await page.goto(path);
    await scan(page, path);
  }
  await page.goto("/wizards");
  await page.getByTestId("nav-more").click();
  await scan(page, "the More menu");
  await page.setViewportSize({ width: 390, height: 844 });
  for (const path of ["/inbox", ...paths]) {
    await page.goto(path);
    await scan(page, `${path} (phone)`);
  }
  expect(problems).toEqual([]);
});

test("an approval, the bar that decides several and its summary have none", async ({ page }) => {
  const wf = await (await page.request.post("/api/v1/projects/prj_default/workflows", { data: { name: `Axe inbox ${Date.now()}` } })).json();
  const ir = {
    ...wf.ir, state: { channels: [{ name: "ask" }, { name: "decision" }] },
    nodes: [
      { id: "n_s", type: "core.set", name: "ask", config: { values: { ask: { who: "Ada", cost: 180, urgent: true } } } },
      { id: "n_ok", type: "core.approval", name: "check", config: { show: "ask", output: "decision" } },
    ],
    edges: [
      { id: "e1", kind: "flow", source: { node: "START" }, target: { node: "n_s" } },
      { id: "e2", kind: "flow", source: { node: "n_s" }, target: { node: "n_ok" } },
      { id: "e3", kind: "flow", source: { node: "n_ok" }, target: { node: "END" } },
    ],
  };
  expect((await page.request.put(`/api/v1/workflows/${wf.id}`, { data: { ir }, headers: { "If-Match": "1" } })).ok()).toBeTruthy();
  for (let i = 0; i < 2; i++) expect((await page.request.post(`/api/v1/workflows/${wf.id}/runs/stream`, { data: { input: {} } })).ok()).toBeTruthy();
  await page.goto("/inbox");
  const items = page.getByTestId("inbox-item").filter({ has: page.locator(`a[href="/workflows/${wf.id}"]`) });
  await expect(items).toHaveCount(2);
  await items.first().getByRole("button", { name: "Edit", exact: true }).click();
  await items.first().getByRole("checkbox", { name: /^Choose:/ }).check();
  await scan(page, "the Inbox with an item being edited");
  await page.getByTestId("inbox-together").getByRole("button", { name: "Approve 1" }).click();
  await scan(page, "the summary before deciding");
  expect(problems).toEqual([]);
});

test("the editor, its panels and the evaluation page have none either", async ({ page }) => {
  await page.goto("/");
  await fromTemplate(page, "support_triage");
  await expect(page.getByTestId("node-classify")).toBeVisible();
  await scan(page, "the editor");
  for (const tab of ["Inspector", "Copilot", "Run", "Test cases", "Versions", "Code"]) {
    await page.getByRole("tab", { name: tab, exact: true }).click();
    await scan(page, `the editor's ${tab} tab`);
  }
  const wfPath = new URL(page.url()).pathname;
  await page.goto(`${wfPath}/evaluation`);
  await scan(page, "the evaluation page");
  expect(problems).toEqual([]);
});

test.describe("dark theme", () => {
  test.use({ colorScheme: "dark" });
  test("the main pages and the editor have none in the dark theme", async ({ page }) => {
    for (const path of ["/", "/inbox", "/knowledge", "/runs", "/settings/general", "/settings/members", "/wizards", "/wizards/support_inbox", "/apps", "/settings/notifications"]) {
      await page.goto(path);
      await scan(page, `${path} (dark)`);
    }
    await page.goto("/");
    await fromTemplate(page, "support_triage");
    await expect(page.getByTestId("node-classify")).toBeVisible();
    await scan(page, "the editor (dark)");
    await page.getByRole("tab", { name: "Code", exact: true }).click();
    await scan(page, "the Code tab (dark)");
    expect(problems).toEqual([]);
  });
});
