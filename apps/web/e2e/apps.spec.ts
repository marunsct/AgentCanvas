import type { APIRequestContext, Page } from "@playwright/test";
import { answerDialog, expect, openPublish, runnableWorkflow, test } from "./fixtures";

// The apps an organisation works in: an admin switches a connector on and connects it, an app's new items start runs,
// a knowledge base follows a folder, and people reach a workflow from Slack and Teams. The server and its database are
// real; only the calls that would leave for a provider (a connection test, a folder list, a token check) are answered here.

const stamp = () => Date.now().toString(36);

/** The connector switched on or off for the shared organisation, whatever an earlier journey left. */
async function switched(api: APIRequestContext, id: string, enabled: boolean): Promise<void> {
  const put = await api.put(`/api/v1/org/connectors/${id}`, { data: { enabled } });
  expect(put.ok(), await put.text()).toBeTruthy();
}

async function openWorkflow(page: Page, id: string): Promise<void> {
  await page.goto(`/workflows/${id}`);
  await expect(page.getByTestId("node-greet")).toBeVisible();
}

test("an admin switches an app on, connects an account with a key and tests it", async ({ page }) => {
  await switched(page.request, "airtable", false);
  await page.route("**/api/v1/connectors/airtable/test", (route) => route.fulfill({ json: { ok: true, detail: "signed in as ops" } }));
  await page.goto("/settings/connectors");
  const row = page.getByTestId("connector-airtable");
  await expect(row.getByText("off", { exact: true })).toBeVisible();
  await row.getByRole("button", { name: "Set up: Airtable" }).click();
  await row.getByRole("checkbox", { name: "Airtable switched on" }).click();
  await expect(row.getByRole("checkbox", { name: "Airtable switched on" })).toBeChecked();
  await expect(row.getByText("on", { exact: true })).toBeVisible();

  const mine = row.getByLabel("your Airtable account", { exact: true });
  const key = mine.getByLabel("your Airtable account API key");
  await expect(key).toHaveAttribute("type", "password");
  await key.fill("pat-e2e-not-a-real-key");
  await mine.getByRole("button", { name: /^(Connect|Replace)$/ }).click();
  await expect(key).toHaveValue(""); // never kept on the page
  await mine.getByRole("button", { name: "Test your Airtable account" }).click();
  await expect(mine.getByRole("status")).toHaveText("Works: signed in as ops");

  await row.getByText("What it can do").click();
  await expect(row).toContainText("Change a record (changes something: asks a person first by default)");
  await expect(row).toContainText("api.airtable.com");
});

test("an app that signs in with OAuth takes the client of the app made at the provider", async ({ page }) => {
  await switched(page.request, "github", true);
  await page.goto("/settings/connectors");
  const row = page.getByTestId("connector-github");
  await row.getByRole("button", { name: "Connect and test: GitHub" }).click();
  const setup = row.getByRole("form", { name: "GitHub set-up" });
  await expect(setup).toContainText("/oauth/callback"); // the redirect address to register
  await setup.getByLabel("client id").fill("e2e-client");
  await setup.getByLabel("client secret").fill("e2e-not-a-real-secret");
  await setup.getByRole("button", { name: "Save" }).click();
  await expect(setup).toContainText("client entered");
  await expect(setup.getByLabel("client secret")).toHaveValue("");
  await expect(row.getByRole("button", { name: /connect your GitHub account/i })).toBeEnabled();
});

test("something new in an app starts a workflow: its settings, what fills each field, and a first read", async ({ page }) => {
  await switched(page.request, "github", true);
  await page.route("**/api/v1/triggers/*/poll-now", (route) => route.fulfill({
    json: { polled: true, primed: true, started: [], found: 3, skipped: [], sample: true, error: null, disabled: false },
  }));
  const wf = await runnableWorkflow(page.request, `Issues ${stamp()}`);
  await openWorkflow(page, wf.id);
  await openPublish(page, "Triggers & schedules");
  const make = page.getByTestId("new-app-trigger");
  await make.getByLabel("app", { exact: true }).selectOption("github");
  await make.getByLabel("app event").selectOption("new_issue");
  const add = make.getByRole("button", { name: "+ App trigger" });
  await expect(add).toBeDisabled();
  await expect(make).toContainText("Fill in owner, repo");
  await make.getByLabel("setting owner").fill("acme");
  await make.getByLabel("setting repo").fill("website");
  await make.getByRole("button", { name: /^Choose what fills each field/ }).click();
  await make.getByTestId("pick-body.title").click(); // the connector's example issue; `who` is the one input field
  await make.getByRole("button", { name: "Save mapping" }).click();
  await expect(make.getByRole("button", { name: "Choose what fills each field (1 chosen)" })).toBeVisible();
  await add.click();

  const made = page.getByTestId("trigger-app");
  await expect(made).toContainText("When New issue in a repository in GitHub");
  await expect(made).toContainText("owner acme, repo website");
  await expect(made).toContainText("GitHub has no service connection"); // the server's own warning
  const stored = await (await page.request.get(`/api/v1/workflows/${wf.id}/triggers`)).json();
  expect(stored[0].config.input_mapping).toEqual({ who: "{{ body.title }}" });

  await made.getByRole("button", { name: "Read now" }).click();
  await expect(made.getByTestId("app-poll-said")).toHaveText(/^First read: it noted where the app is/);
  await made.getByRole("button", { name: "Disable" }).click();
  await expect(made.getByText("off", { exact: true })).toBeVisible();
  await made.getByRole("button", { name: /^delete trigger/ }).click();
  await answerDialog(page);
  await expect(made).toHaveCount(0);
});

test("a knowledge base follows a Google Drive folder, and says why a sync could not run", async ({ page }) => {
  await switched(page.request, "google_drive", true);
  const browse = "**/api/v1/connectors/google_drive/browse*";
  await page.route(browse, (route) => route.fulfill({
    json: new URL(route.request().url()).searchParams.get("path") ? [] : [{ id: "f1", name: "Policies" }, { id: "f2", name: "Press" }],
  }));
  const name = `drive-${stamp()}`;
  const kb = await (await page.request.post("/api/v1/projects/prj_default/knowledge", { data: { name } })).json();
  await page.goto("/knowledge");
  await page.getByRole("navigation", { name: "knowledge bases" }).getByRole("button", { name: new RegExp(`^${name}`) }).click();
  const mine = page.getByRole("region", { name: `knowledge base ${name}` });
  await mine.getByRole("button", { name: "Add a Google Drive folder…" }).click();
  await mine.getByTestId("kb-folders").getByRole("button", { name: "Policies" }).click();
  await expect(mine.getByTestId("kb-folders")).toContainText("No folders inside.");
  // following a folder syncs it at once: nobody connected Drive here, so the server's own answer says that
  await mine.getByRole("button", { name: "Follow Policies" }).click();
  const source = mine.getByTestId("kb-source");
  await expect(source).toContainText("Policies · Google Drive");
  await expect(mine.getByTestId("kb-source-last")).toContainText("no service connection");
  const kept = await (await page.request.get(`/api/v1/knowledge/${kb.id}/sources`)).json();
  expect(kept.map((s: { config: unknown }) => s.config)).toEqual([{ folder_id: "f1" }]);

  await mine.getByLabel("who finds Policies").selectOption("mirror");
  await answerDialog(page); // its files are hidden until a sync has read who may open each
  await expect(mine.getByLabel("who finds Policies")).toHaveValue("mirror");
  await mine.getByRole("button", { name: "remove source Policies" }).click();
  await answerDialog(page);
  await expect(source).toHaveCount(0);
  expect((await page.request.delete(`/api/v1/knowledge/${kb.id}`)).ok()).toBeTruthy();
});

test("a published workflow is set up as a Slack bot and a Teams bot", async ({ page }) => {
  const wf = await runnableWorkflow(page.request, `Helpdesk ${stamp()}`);
  const { deployment } = await (await page.request.post(`/api/v1/workflows/${wf.id}/publish`, { data: {} })).json();
  // Slack's answer to the token: the rest of the panel is the server's own
  let sent: Record<string, unknown> | null = null;
  await page.route(`**/api/v1/deployments/${deployment.id}/channels/slack`, async (route) => {
    const request = route.request();
    const body = request.method() === "PUT" ? request.postDataJSON() as Record<string, unknown> : {};
    if ("bot_token" in body) sent = body;
    if (request.method() === "DELETE") sent = null;
    if (!sent) return route.continue();
    const real = await (await page.request.get(`/api/v1/deployments/${deployment.id}/channels/slack`)).json();
    return route.fulfill({ json: { ...real, status: "ready", team_name: "Acme", token_set: true, secret_set: true } });
  });
  await openWorkflow(page, wf.id);
  await openPublish(page, "Share & embed");

  const slack = page.getByTestId("slack-section-prod");
  const id = `slack-${deployment.id}`;
  await slack.locator("summary").click();
  await slack.getByTestId(`${id}-start`).click();
  await expect(slack.getByTestId(`${id}-status`)).toContainText("Waiting for the bot token and the signing secret");
  const manifest = JSON.parse((await slack.getByTestId(`${id}-manifest`).textContent()) ?? "{}");
  expect(manifest.settings.event_subscriptions.request_url).toBe(await slack.getByTestId(`${id}-events`).textContent());
  await slack.getByTestId(`${id}-approvals`).click();
  await expect(slack.getByTestId(`${id}-approvals`)).not.toBeChecked();
  await slack.getByLabel(/^Bot token/).fill("e2e-bot-token");
  await slack.getByLabel(/^Signing secret/).fill("e2e-signing-secret");
  await slack.getByRole("button", { name: "Save", exact: true }).click();
  await expect(slack.getByTestId(`${id}-status`)).toContainText("Ready · workspace Acme");
  expect(sent).toEqual({ bot_token: "e2e-bot-token", signing_secret: "e2e-signing-secret" });
  await expect(slack.getByLabel(/^Bot token/)).toHaveValue(""); // never kept on the page
  await slack.getByTestId(`${id}-remove`).click();
  await answerDialog(page);
  await expect(slack.getByTestId(`${id}-start`)).toBeVisible();

  const teams = page.getByTestId("teams-section-prod");
  const bot = `teams-${deployment.id}`;
  await teams.locator("summary").click();
  await teams.getByTestId(`${bot}-start`).click();
  await expect(teams.getByTestId(`${bot}-endpoint`)).toContainText("/v1/channels/teams/");
  await expect(teams.getByTestId(`${bot}-package`)).toBeDisabled(); // the app needs the bot's id
  await teams.getByLabel(/^Microsoft App ID/).fill("11111111-1111-4111-8111-111111111111");
  await teams.getByRole("button", { name: "Save", exact: true }).click();
  await expect(teams.getByTestId(`${bot}-status`)).toContainText("App ID 11111111-1111-4111-8111-111111111111");
  await expect(teams.getByTestId(`${bot}-package`)).toBeEnabled();
});
