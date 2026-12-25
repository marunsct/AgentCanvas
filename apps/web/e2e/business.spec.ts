import { readFile } from "node:fs/promises";
import type { APIRequestContext, Locator, Page } from "@playwright/test";
import { answerDialog, expect, openPublish, runnableWorkflow, test, waitsForMe } from "./fixtures";
import { workbook } from "./xlsx";

// A business user's daily work (N5 to N8): set up a job from questions and see what its sample would do, read and
// decide what waits (one item, several at once), run an app for the rows of an Excel file, and find who is told.

const DRAFT = "**Who:** {{ state.who }}\n**What for:** a second monitor";

/** A workflow that asks a person to approve a text made from its input. */
async function approval(api: APIRequestContext, name: string): Promise<{ id: string }> {
  const wf = await (await api.post("/api/v1/projects/prj_default/workflows", { data: { name } })).json();
  const ir = {
    ...wf.ir, state: { channels: [{ name: "who" }, { name: "draft" }, { name: "decision" }] },
    nodes: [
      { id: "n_draft", type: "core.set", name: "write", config: { values: { draft: DRAFT } } },
      { id: "n_ok", type: "core.approval", name: "check", label: "Manager approval", config: { show: "draft", output: "decision" } },
    ],
    edges: [
      { id: "e1", kind: "flow", source: { node: "START" }, target: { node: "n_draft" } },
      { id: "e2", kind: "flow", source: { node: "n_draft" }, target: { node: "n_ok" } },
      { id: "e3", kind: "flow", source: { node: "n_ok" }, target: { node: "END" } },
    ],
  };
  const put = await api.put(`/api/v1/workflows/${wf.id}`, { data: { ir }, headers: { "If-Match": "1" } });
  expect(put.ok(), await put.text()).toBeTruthy();
  return wf;
}

/** Runs that wait at the approval, one for each name; only this workflow's items show in the Inbox. */
async function waiting(page: Page, wf: { id: string }, who: string[]): Promise<Locator> {
  for (const w of who) {
    expect((await page.request.post(`/api/v1/workflows/${wf.id}/runs/stream`, { data: { input: { who: w } } })).ok()).toBeTruthy();
  }
  await page.goto("/inbox");
  const items = page.getByTestId("inbox-item").filter({ has: page.locator(`a[href="/workflows/${wf.id}"]`) });
  await expect(items).toHaveCount(who.length, { timeout: 15_000 });
  return items;
}

const appOf = async (api: APIRequestContext, wf: string): Promise<string> => {
  const pub = await (await api.post(`/api/v1/workflows/${wf}/publish`, { data: {} })).json();
  const on = await api.put(`/api/v1/deployments/${pub.deployment.id}/app`, { data: { enabled: true } });
  expect(on.ok(), await on.text()).toBeTruthy();
  return pub.deployment.id;
};

test("a wizard is found from the top bar, and its sample shows what it would send", async ({ page }) => {
  await page.setViewportSize({ width: 1400, height: 800 });
  await page.goto("/");
  await page.getByTestId("wizards-link").click();
  await page.getByTestId("wizard-approve_requests").click();
  await page.getByLabel("Who should hear when it stops working?").fill(""); // the development sign-in has no real address
  await page.getByTestId("wizard-create").click();
  await expect(page.getByTestId("wizard-done")).toBeVisible({ timeout: 30_000 });
  await page.getByTestId("wizard-sample").click();
  const outcome = page.getByTestId("wizard-outcome");
  await expect(outcome).toBeVisible({ timeout: 45_000 });
  await expect(outcome).toContainText("asks a person and shows them:");
  await expect(outcome.getByTestId("would-send-email")).toContainText("sam@example.com");
  await expect(outcome.getByTestId("wizard-nothing-sent")).toBeVisible();
  // then on to the checklist, on a page of its own, where the people who approve have a line
  await page.getByTestId("wizard-go-live").click();
  await expect(page).toHaveURL(/\/workflows\/[^/]+\/go-live$/);
  await expect(page.getByTestId("go-live-approver_notices")).toContainText("The people who approve are told");
});

test("the checklist says when nobody is told of an approval, and leads to where that is set", async ({ page }) => {
  const wf = await approval(page.request, `Quiet ${Date.now()}`);
  await page.goto(`/workflows/${wf.id}`);
  await openPublish(page);
  const line = page.getByTestId("go-live-approver_notices");
  await expect(line).toContainText("nobody is told");
  await page.getByTestId("go-live-fix-approver_notices").click(); // this server has no mail server to switch on
  await expect(page).toHaveURL(/\/settings\/notifications$/);
  await expect(page.getByLabel("Teams webhook address")).toBeVisible();
});

test("what a step names me for is decided on Waiting for me", async ({ page }) => {
  const name = `For me ${Date.now()}`;
  await waitsForMe(page.request, name);
  await page.goto("/waiting");
  const item = page.getByTestId("waiting-item").filter({ hasText: name });
  await expect(item).toContainText("Approve the refund");
  await expect(item).toContainText("Refund 80 EUR to Sam Lee");
  await item.getByRole("button", { name: "Approve", exact: true }).click();
  await expect(item).toHaveCount(0);
});

test("what waits reads as text, and is edited as text", async ({ page }) => {
  const items = await waiting(page, await approval(page.request, `Readable ${Date.now()}`), ["Sam Lee"]);
  const value = items.getByTestId("decision-value");
  await expect(value.locator("strong").first()).toHaveText("Who:");
  await expect(value).toContainText("Sam Lee");
  await expect(value).not.toContainText("**");
  await expect(value).not.toContainText("\\n");
  await items.getByRole("button", { name: "Edit" }).click();
  const box = items.getByRole("textbox", { name: "value to approve" });
  await expect(box).toHaveValue("**Who:** Sam Lee\n**What for:** a second monitor");
  await box.fill("A smaller monitor");
  await items.getByRole("button", { name: "Approve with edits" }).click();
  await expect(items).toHaveCount(0);
});

test("several approvals of one step are decided at once, and one that is gone is named", async ({ page }) => {
  const items = await waiting(page, await approval(page.request, `Together ${Date.now()}`), ["Ada", "Bo", "Cy"]);
  await items.first().getByRole("checkbox", { name: /^Choose:/ }).check();
  const bar = page.getByTestId("inbox-together");
  await bar.getByRole("button", { name: "Choose all 3 like this" }).click();
  await expect(bar).toContainText("3 chosen");
  await bar.getByRole("button", { name: "Approve 3" }).click();
  await expect(page.getByTestId("together-summary").getByRole("listitem")).toHaveCount(3);
  // while the summary is read, somebody else decides one of them (and the list is not fetched again before the answer)
  await page.route("**/api/v1/inbox", (route) => route.abort());
  const id = ((await items.first().getAttribute("id")) ?? "").replace(/^inbox-/, "");
  expect((await page.request.post(`/api/v1/inbox/${id}/decision`, { data: { value: { approved: false } } })).ok()).toBeTruthy();
  await page.unroute("**/api/v1/inbox");
  await answerDialog(page);
  const result = page.getByTestId("together-result");
  await expect(result).toContainText("2 items approved.");
  await expect(result).toContainText("1 was not decided:");
  await expect(items).toHaveCount(0, { timeout: 15_000 });
});

test("an app runs for the rows of an Excel file, and gives the results as Excel or CSV", async ({ page }) => {
  const app = await appOf(page.request, (await runnableWorkflow(page.request, `Rows ${Date.now()}`)).id);
  await page.goto(`/apps/${app}`);
  await page.getByTestId("bulk-file").setInputFiles({
    name: "people.xlsx", mimeType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    buffer: workbook({ Notes: [["read the other sheet"], ["x"]], People: [["who", "age"], ["Ada", 36], ["Bo & Co", 7]] }),
  });
  const mapping = page.getByTestId("bulk-mapping");
  await mapping.getByLabel("Sheet").selectOption("People");
  await expect(mapping).toContainText("2 rows in people.xlsx");
  await expect(mapping.getByLabel("who")).toHaveValue("who");
  await page.getByTestId("bulk-start").click();
  await expect(page.getByTestId("bulk-progress")).toContainText("2 done", { timeout: 30_000 });
  const excel = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download results" }).click(); // the kind of file it came as
  const file = await excel;
  expect(file.suggestedFilename()).toMatch(/\.xlsx$/);
  expect((await readFile(await file.path())).subarray(0, 2).toString()).toBe("PK");
  const csv = page.waitForEvent("download");
  await page.getByRole("button", { name: "as CSV" }).click();
  expect((await readFile(await (await csv).path())).toString("utf8")).toContain("Hello Ada");
});

test("rows of a bulk run that wait are decided from its link to the Inbox", async ({ page }) => {
  const app = await appOf(page.request, (await approval(page.request, `Batch ${Date.now()}`)).id);
  await page.goto(`/apps/${app}`);
  await page.getByTestId("bulk-file").setInputFiles({ name: "asks.csv", mimeType: "text/csv", buffer: Buffer.from("who\nAda\nBo\n") });
  await page.getByTestId("bulk-start").click();
  await page.getByRole("link", { name: "Decide the 2 waiting rows in the Inbox" }).click({ timeout: 30_000 });
  await expect(page).toHaveURL(/\/inbox\?batch=/);
  await expect(page.getByTestId("inbox-batch")).toContainText("2 rows of asks.csv waiting here.");
  await expect(page.getByTestId("inbox-row").first()).toContainText("of asks.csv");
  await page.getByTestId("inbox-item").first().getByRole("checkbox").check();
  await page.getByRole("button", { name: "Choose all 2 like this" }).click();
  await page.getByRole("button", { name: "Reject 2" }).click();
  await answerDialog(page);
  await expect(page.getByTestId("together-result")).toContainText("2 items rejected.");
});

test("the wizards and the Inbox speak German when the person chooses it", async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem("agentcanvas.locale", "de")); // this browser only
  await page.goto("/wizards");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Aufgabe einrichten");
  await page.goto("/inbox");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Posteingang");
  expect(await page.evaluate(() => document.documentElement.lang)).toBe("de");
});

test("whoever sends a public form can follow it on a page of their own", async ({ page }) => {
  const wf = await approval(page.request, `Form ${Date.now()}`);
  const form = await page.request.post(`/api/v1/workflows/${wf.id}/triggers`, { data: { kind: "form", config: {
    title: "Ask us", fields: ["who"], labels: { who: "Your name" }, status_page: true, status_fields: [] } } });
  expect(form.ok(), await form.text()).toBeTruthy();
  await page.goto((await form.json()).form_url);
  await page.getByLabel("Your name").fill("Sam Lee");
  await page.getByRole("button", { name: "Send" }).click();
  await page.getByRole("link", { name: "See how it is going" }).click();
  await expect(page).toHaveURL(/\/f\/status#fs_/);
  const status = page.getByTestId("form-status");
  await expect(status).toContainText("Still in progress");
  const items = (await (await page.request.get("/api/v1/inbox")).json()) as { id: string; workflow_id: string }[];
  const item = items.find((i) => i.workflow_id === wf.id)!;
  await page.request.post(`/api/v1/inbox/${item.id}/decision`, { data: { value: { approved: false } } });
  await expect(async () => {
    await page.getByRole("button", { name: "Check again" }).click({ timeout: 1000 });
    await expect(status).toContainText("Not accepted", { timeout: 1000 });
  }).toPass({ timeout: 20_000 });
  await expect(page.locator("body")).not.toContainText("second monitor"); // what was refused is not shown
});
