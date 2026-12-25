import { answerDialog, expect, openPublish, runInput, test } from "./fixtures";

// Sprint 8 (M6-T1, M6-T9): save a run as a test case, version the workflow, break it, see red + the diff.

test("saved test case turns red after an edit; the diff shows the edited step", async ({ page }) => {
  const api = page.request;
  const wf = await (await api.post("/api/v1/projects/prj_default/workflows", { data: { name: `Release ${Date.now()}` } })).json();
  const ir = (out: string) => ({
    ...wf.ir, state: { channels: [{ name: "who" }, { name: "out" }] },
    nodes: [{ id: "n_g", type: "core.set", name: "greet", config: { values: { out } } }],
    edges: [
      { id: "e1", kind: "flow", source: { node: "START" }, target: { node: "n_g" } },
      { id: "e2", kind: "flow", source: { node: "n_g" }, target: { node: "END" } },
    ],
  });
  expect((await api.put(`/api/v1/workflows/${wf.id}`, { data: { ir: ir("Hi {{ state.who }}") }, headers: { "If-Match": "1" } })).ok()).toBeTruthy();

  await page.goto(`/workflows/${wf.id}`);
  await page.getByRole("tab", { name: "Run", exact: true }).click();
  await (await runInput(page)).fill('{"who": "Ada"}');
  await page.getByRole("button", { name: "▶ Run" }).click();
  await expect(page.getByTestId("run-output")).toContainText("Hi Ada");
  await page.getByRole("button", { name: "Save as test case" }).click();
  await answerDialog(page, "greets Ada");
  await expect(page.getByRole("status").filter({ hasText: "saved" })).toBeVisible();

  await page.getByRole("tab", { name: "Test cases" }).click();
  await page.getByRole("button", { name: "▶ Run tests" }).click();
  await expect(page.getByTestId("test-summary")).toHaveText("1 passed · 0 failed");

  await page.getByRole("tab", { name: "Versions" }).click();
  await page.getByLabel("version message").fill("first");
  await page.getByRole("button", { name: "Save version" }).click();
  await expect(page.getByTestId("version-1.0.0")).toContainText("first");

  const cur = await (await api.get(`/api/v1/workflows/${wf.id}`)).json();
  await api.put(`/api/v1/workflows/${wf.id}`, { data: { ir: ir("Bye {{ state.who }}") }, headers: { "If-Match": String(cur.version) } });
  await page.reload();
  await page.getByRole("tab", { name: "Test cases" }).click();
  await page.getByRole("button", { name: "▶ Run tests" }).click();
  await expect(page.getByTestId("test-summary")).toHaveText("0 passed · 1 failed");
  await expect(page.getByTestId("case-greets Ada")).toContainText("data field 'out': expected 'Hi Ada', got 'Bye Ada'");

  await page.getByRole("tab", { name: "Versions" }).click();
  await page.getByTestId("version-1.0.0").getByRole("button", { name: "Compare" }).click();
  await expect(page.getByTestId("diff-summary")).toContainText("1 step changed");
  await expect(page.getByTestId("node-greet")).toHaveClass(/diff-changed/);
  await expect(page.getByTestId("contract-diff")).toContainText("Compatible with v1.0.0");
});

test("export the draft for Kubernetes, seeing what it needs first", async ({ page }) => {
  const api = page.request;
  const wf = await (await api.post("/api/v1/projects/prj_default/workflows", { data: { name: `Export ${Date.now()}` } })).json();
  await page.goto(`/workflows/${wf.id}`);
  await openPublish(page, "Export");
  await page.getByTestId("export-open").click();
  await page.getByLabel("Where it will run").selectOption("kubernetes");
  await expect(page.getByTestId("export-needs")).toContainText("kubectl");
  await expect(page.getByTestId("export-needs")).toContainText("IMAGE_REPOSITORY");
  const download = page.waitForEvent("download");
  await page.getByTestId("export-download").click();
  expect((await download).suggestedFilename()).toMatch(/\.zip$/);
});

test("publish from the Publish drawer, then call the endpoint with the key", async ({ page }) => {
  const api = page.request;
  const wf = await (await api.post("/api/v1/projects/prj_default/workflows", { data: { name: `Publish ${Date.now()}` } })).json();
  const ir = {
    ...wf.ir, state: { channels: [{ name: "who" }, { name: "out" }] },
    nodes: [{ id: "n_g", type: "core.set", name: "greet", config: { values: { out: "Hi {{ state.who }}" } } }],
    edges: [
      { id: "e1", kind: "flow", source: { node: "START" }, target: { node: "n_g" } },
      { id: "e2", kind: "flow", source: { node: "n_g" }, target: { node: "END" } },
    ],
  };
  await api.put(`/api/v1/workflows/${wf.id}`, { data: { ir }, headers: { "If-Match": "1" } });
  await page.goto(`/workflows/${wf.id}`);
  await openPublish(page);
  await page.getByRole("button", { name: "Publish to prod" }).click();
  await expect(page.getByTestId("publish-checklist")).toContainText("no test cases");
  await expect(page.getByTestId("deployment-prod")).toContainText("v1.0.0");
  const key = (await page.getByTestId("api-key").locator("code").textContent())!.trim();
  const deps = await (await api.get(`/api/v1/workflows/${wf.id}/deployments`)).json();
  const res = await api.post(`/api/v1/deployments/${deps[0].id}/runs/wait`, {
    data: { input: { who: "Ada" } }, headers: { Authorization: `Bearer ${key}` },
  });
  expect((await res.json()).output.out).toBe("Hi Ada");
  // S15: the same deployment as an MCP server, with a Claude Desktop setting to paste
  await page.getByTestId("connect-prod").locator("summary").click();
  await expect(page.getByTestId("connect-mcp")).toContainText(`/v1/deployments/${deps[0].id}/mcp`);
  await expect(page.getByTestId("connect-claude")).toContainText(key);
  const mcpUrl = (await page.getByTestId("connect-mcp").textContent())!.trim();
  const tools = await api.post(mcpUrl, {
    data: { jsonrpc: "2.0", id: 1, method: "tools/call", params: { name: wf.name.toLowerCase().replace(/[^a-z0-9_-]+/g, "_"), arguments: { who: "Lin" } } },
    headers: { Authorization: `Bearer ${key}` },
  });
  expect((await tools.json()).result.structuredContent.output.out).toBe("Hi Lin");
});

test("add a webhook and a cron trigger", async ({ page }) => {
  const api = page.request;
  // a project of its own: a release gate another journey leaves in the shared one asks every new trigger for an environment
  const project = await (await api.post("/api/v1/projects", { data: { name: `Triggers ${Date.now()}` } })).json();
  const wf = await (await api.post(`/api/v1/projects/${project.id}/workflows`, { data: { name: "Triggers" } })).json();
  await page.goto(`/workflows/${wf.id}`);
  await openPublish(page, "Triggers & schedules");
  await page.getByRole("button", { name: "+ Webhook" }).click();
  // by default the address itself is the secret; code of your own signs its calls with a secret instead
  await expect(page.getByTestId("webhook-secret")).toContainText(/Secret address .*\/api\/v1\/hooks\/trg_\w+\/hk_/);
  await page.getByLabel("how the sender proves it is them").selectOption("agentcanvas");
  await page.getByRole("button", { name: "+ Webhook" }).click();
  await expect(page.getByTestId("webhook-secret")).toContainText("whsec_");
  await page.getByLabel("cron schedule").fill("*/5 * * * *");
  await page.getByRole("button", { name: "+ Schedule" }).click();
  await expect(page.getByTestId("trigger-cron")).toContainText("*/5 * * * *");
  await page.getByLabel("cron schedule").fill("nope");
  // HELP-10: a schedule that cannot be read is not sent; the button waits and the preview says why
  await expect(page.getByRole("button", { name: "+ Schedule" })).toBeDisabled();
  await expect(page.getByTestId("cron-preview")).toContainText("Not a schedule yet");
  await page.getByTestId("trigger-cron").getByRole("button", { name: "Disable" }).click();
  await expect(page.getByTestId("trigger-cron")).toContainText("off");
});

test("blast radius overlay and dry-run toggle", async ({ page }) => {
  const api = page.request;
  const wf = await (await api.post("/api/v1/projects/prj_default/workflows", { data: { name: `Blast ${Date.now()}`, template: "ticket_triage" } })).json();
  await page.goto(`/workflows/${wf.id}`);
  await page.getByTestId("more-menu").click();
  await page.getByRole("menuitemcheckbox", { name: "Blast radius" }).click();
  await expect(page.getByTestId("blast-classify")).toHaveText("$"); // model calls spend money
  await page.getByRole("tab", { name: "Run", exact: true }).click();
  await page.getByLabel("dry run").check();
  await expect(page.getByTestId("debug-badge")).toContainText("dry run");
});

test("frame steps with a labelled visual group, then remove it", async ({ page }) => {
  const api = page.request;
  const wf = await (await api.post("/api/v1/projects/prj_default/workflows", { data: { name: `Frames ${Date.now()}`, template: "ticket_triage" } })).json();
  await page.goto(`/workflows/${wf.id}`);
  await page.getByTestId("node-classify").click();
  await page.getByTestId("more-menu").click();
  await page.getByRole("menuitem", { name: "▭ Frame" }).click();
  await answerDialog(page, "Intake");
  await expect(page.getByTestId("frame-Intake")).toBeVisible();
  await expect(page.locator(".save-state")).toHaveText("Saved");
  const saved = await (await api.get(`/api/v1/workflows/${wf.id}`)).json();
  expect(saved.ir.metadata.groups[0]).toMatchObject({ label: "Intake", members: ["n_cls"] });
  await page.getByTestId("node-classify").click(); // the frame never blocks its steps
  await page.getByRole("button", { name: "remove frame Intake" }).click();
  await expect(page.getByTestId("frame-Intake")).toHaveCount(0);
});
