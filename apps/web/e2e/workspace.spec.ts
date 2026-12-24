import type { Locator, Page } from "@playwright/test";
import { answerDialog, expect, runInput, test } from "./fixtures";

// Sprint 7 acceptance (J3 part 1): a Script node backed by a workspace file, edited in the browser, runs.

const handle = (page: Page, node: string, id: string) =>
  page.locator(`[data-testid="node-${node}"] .react-flow__handle[data-handleid="${id}"]`);

async function connect(page: Page, from: Locator, to: Locator) {
  await expect(page.locator(".save-state")).toHaveText("Saved");
  const a = (await from.boundingBox())!;
  const b = (await to.boundingBox())!;
  await page.mouse.move(a.x + a.width / 2, a.y + a.height / 2);
  await page.mouse.down();
  await page.mouse.move(b.x + b.width / 2, b.y + b.height / 2, { steps: 12 });
  await page.mouse.up();
}

async function typeCode(page: Page, code: string) {
  await page.locator(".cm-content").click();
  await page.keyboard.press("ControlOrMeta+a");
  await page.keyboard.press("Delete");
  await page.keyboard.insertText(code);
}

test("script node: scaffold its file, edit it with ruff feedback, run the new code", async ({ page }) => {
  const stamp = Date.now();
  await page.goto("/");
  await page.getByLabel("workflow name").fill(`Script ${stamp}`);
  await page.getByRole("button", { name: "Create empty" }).click();
  await page.getByRole("button", { name: "+ Data field", exact: true }).click();
  await page.getByLabel("data field name").first().fill("text");
  await page.getByLabel("data field name").first().blur();
  await expect(page.locator(".save-state")).toHaveText("Saved");

  await page.getByTestId("palette-core.script").dragTo(page.locator(".react-flow__pane"), { targetPosition: { x: 330, y: 180 } });
  await expect(page.getByTestId("node-run_code")).toBeVisible();
  await page.locator("input[id$='_import_path']").fill("");
  await page.locator("input[id$='_import_path']").blur();
  // a unique node name keeps parallel runs of this journey apart (one shared workspace)
  await page.getByLabel("block name").fill(`shout_${stamp}`);
  await page.getByLabel("block name").blur();
  await page.getByRole("button", { name: `+ Create the code file shout_${stamp}.py` }).click();
  await expect(page.getByTestId("open-script")).toBeVisible();

  await connect(page, handle(page, "START", "next"), handle(page, `shout_${stamp}`, "in"));
  await connect(page, handle(page, `shout_${stamp}`, "next"), handle(page, "END", "in"));
  await expect(page.locator(".react-flow__edge")).toHaveCount(2);
  const editorUrl = page.url();

  // edit in the workspace: ruff flags the undefined name, the fix clears it
  await page.getByTestId("open-script").click();
  await expect(page.getByTestId("code-editor")).toContainText("def run(state: dict) -> dict:");
  await typeCode(page, "def run(state):\n    return {'text': state['text'].upper() + suffix}\n");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByTestId("lint")).toContainText("F821");
  await typeCode(page, "def run(state):\n    return {'text': state['text'].upper() + '!'}\n");
  await page.keyboard.press("ControlOrMeta+s");
  await expect(page.getByTestId("lint")).toContainText("ruff: no problems");

  await page.goto(editorUrl);
  await page.getByRole("tab", { name: "Run", exact: true }).click();
  await (await runInput(page)).fill('{"text": "hello"}');
  await page.getByRole("button", { name: "▶ Run" }).click();
  await expect(page.getByTestId("run-output")).toContainText("HELLO!", { timeout: 10_000 });
});

test("custom node from the workspace appears in the palette and runs", async ({ page }) => {
  const stamp = Date.now();
  const type = `acme.greet_${stamp}`;
  const src = [
    "from agentcanvas.sdk import canvas_node",
    "",
    "",
    `@canvas_node(name="${type}", label="Greet ${stamp}", category="Acme", writes=["text"],`,
    '             config={"type": "object", "properties": {"greeting": {"type": "string", "default": "Hello"}}})',
    "def greet(state, cfg):",
    "    return {'text': f\"{cfg.get('greeting', 'Hello')}, {state.get('text')}!\"}",
    "",
  ].join("\n");
  const saved = await page.request.put(`/api/v1/projects/prj_default/files/nodes/greet_${stamp}.py`, { data: { content: src } });
  expect(saved.ok()).toBeTruthy();

  await page.goto("/");
  await page.getByLabel("workflow name").fill(`Custom ${stamp}`);
  await page.getByRole("button", { name: "Create empty" }).click();
  await page.getByRole("button", { name: "+ Data field", exact: true }).click();
  await page.getByLabel("data field name").first().fill("text");
  await page.getByLabel("data field name").first().blur();
  await expect(page.locator(".save-state")).toHaveText("Saved");

  const item = page.getByTestId(`palette-${type}`);
  await expect(item).toContainText("workspace");
  await item.dragTo(page.locator(".react-flow__pane"), { targetPosition: { x: 330, y: 180 } });
  const nodeName = `greet_${stamp}`;
  await expect(page.getByTestId(`node-${nodeName}`)).toBeVisible();
  await page.locator("input[id$='_greeting']").fill("Hi");
  await page.locator("input[id$='_greeting']").blur();

  await connect(page, handle(page, "START", "next"), handle(page, nodeName, "in"));
  await connect(page, handle(page, nodeName, "next"), handle(page, "END", "in"));
  await expect(page.getByText("No problems — the workflow can run.")).toBeVisible({ timeout: 10_000 });
  await page.getByRole("tab", { name: "Run", exact: true }).click();
  await (await runInput(page)).fill('{"text": "Ada"}');
  await page.getByRole("button", { name: "▶ Run" }).click();
  await expect(page.getByTestId("run-output")).toContainText("Hi, Ada!", { timeout: 10_000 });
});

test("secrets are write-only, and live in Settings", async ({ page }) => {
  const name = `E2E_TOKEN_${Date.now()}`;
  await page.goto("/workspace");
  await page.getByTestId("secrets-link").click();
  await expect(page).toHaveURL(/\/settings\/secrets$/);
  await page.getByLabel("secret name").fill(name);
  await page.getByLabel("secret value").fill("s3cr3t-value-e2e");
  await page.getByRole("button", { name: "Save secret" }).click();
  await expect(page.getByRole("region", { name: "secrets" })).toContainText(name);
  await expect(page.locator("body")).not.toContainText("s3cr3t-value-e2e");
  await page.getByRole("button", { name: `delete secret ${name}` }).click();
  await answerDialog(page);
  await expect(page.getByRole("region", { name: "secrets" })).not.toContainText(name);
});

test("the sandbox policy is scaffolded and checked", async ({ page }) => {
  await page.request.delete("/api/v1/projects/prj_default/files/sandbox.json"); // fresh
  await page.goto("/workspace");
  await page.getByRole("button", { name: "Open the sandbox policy as a file" }).click();
  await expect(page.getByTestId("code-editor")).toContainText('"egress": []');
  await expect(page.getByTestId("lint")).toContainText("no problems");
  const policy = { egress: [], inject: [{ name: "crm", hosts: ["api.crm.example.com"], headers: { Authorization: "Bearer {{ secret.NOPE_E2E }}" } }] };
  await typeCode(page, JSON.stringify(policy));
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByTestId("lint")).toContainText("E083"); // the project has no such secret
  await expect(page.getByTestId("lint")).toContainText("W082"); // in-process scripts cannot enforce egress
  await page.request.delete("/api/v1/projects/prj_default/files/sandbox.json");
});

test("switching files with unsaved changes asks first, and Keep editing keeps them", async ({ page }) => {
  const stamp = Date.now();
  for (const name of ["a", "b"]) {
    await page.request.put(`/api/v1/projects/prj_default/files/scripts/guard_${stamp}_${name}.py`, { data: { content: `x = "${name}"\n` } });
  }
  await page.goto(`/workspace?file=scripts/guard_${stamp}_a.py`);
  await typeCode(page, "# unsaved");
  await page.getByRole("button", { name: `scripts/guard_${stamp}_b.py` }).click();
  const dialog = page.getByTestId("dialog");
  await expect(dialog).toContainText("Discard your changes");
  await dialog.getByRole("button", { name: "Keep editing" }).click();
  await expect(page).toHaveURL(new RegExp(`guard_${stamp}_a\\.py`));
  await expect(page.locator(".cm-content")).toContainText("# unsaved");
  // another page (here a link on this one) and Back ask the same way
  await page.getByTestId("secrets-link").click();
  await expect(dialog).toContainText("Discard your changes");
  await dialog.getByRole("button", { name: "Keep editing" }).click();
  await expect(page).toHaveURL(new RegExp(`/workspace\\?file=.*guard_${stamp}_a\\.py`));
  await expect(page.locator(".cm-content")).toContainText("# unsaved");
  await page.getByRole("button", { name: `scripts/guard_${stamp}_b.py` }).click();
  await dialog.getByRole("button", { name: "Discard changes" }).click();
  await expect(page).toHaveURL(new RegExp(`guard_${stamp}_b\\.py`));
});

test("a workspace file is renamed in place", async ({ page }) => {
  const stamp = Date.now();
  await page.request.put(`/api/v1/projects/prj_default/files/scripts/mv_${stamp}.py`, { data: { content: "x = 1\n" } });
  await page.goto(`/workspace?file=scripts/mv_${stamp}.py`);
  await page.getByRole("button", { name: "Rename / move…" }).click();
  await answerDialog(page, `scripts/moved/mv_${stamp}.py`);
  await expect(page).toHaveURL(new RegExp(`moved(/|%2F)mv_${stamp}\\.py`));
  await expect(page.getByRole("button", { name: `scripts/moved/mv_${stamp}.py` })).toBeVisible();
});
