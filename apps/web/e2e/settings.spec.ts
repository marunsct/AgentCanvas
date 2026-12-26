import { readFileSync } from "node:fs";
import { answerDialog, expect, openMore, runnableWorkflow, test } from "./fixtures";

// The app shell and Settings: make a project from the top bar's project menu, rename it in Settings › General,
// then delete it (typing its name) and land in another project. Uses a project of its own.

test("create, rename and delete a project from the shell and Settings", async ({ page }) => {
  const stamp = Date.now();
  await page.goto("/");
  await page.getByTestId("project-switcher").click();
  await page.getByTestId("new-project").click();
  await answerDialog(page, `Shell ${stamp}`);
  await expect(page.getByTestId("project-name")).toHaveText(`Shell ${stamp}`);

  await page.getByTestId("settings-link").click();
  await expect(page).toHaveURL(/\/settings\/general$/);
  await page.getByLabel("project name").fill(`Renamed ${stamp}`);
  await page.getByRole("button", { name: "Rename" }).click();
  await expect(page.getByTestId("project-name")).toHaveText(`Renamed ${stamp}`);

  await page.getByTestId("delete-project").click();
  await answerDialog(page, `Renamed ${stamp}`);
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByTestId("project-name")).not.toHaveText(`Renamed ${stamp}`);
  const names = (await (await page.request.get("/api/v1/projects")).json()).map((p: { name: string }) => p.name);
  expect(names).not.toContain(`Renamed ${stamp}`);
});

test("the top bar reaches every page, and the old addresses lead into Settings", async ({ page }) => {
  await page.goto("/");
  for (const [link, url] of [["knowledge-link", /\/knowledge$/], ["memory-link", /\/memory$/], ["events-link", /\/events$/],
    ["workspace-link", /\/workspace$/]] as const) {
    await openMore(page, link);
    await expect(page).toHaveURL(url);
    await expect(page.getByTestId("nav-more")).toContainText("More: "); // the bar still says where you are
  }
  await page.setViewportSize({ width: 1400, height: 800 }); // room for all the links people use daily
  for (const [link, url] of [["inbox-link", /\/inbox$/], ["wizards-link", /\/wizards$/], ["apps-link", /\/apps$/], ["runs-link", /\/runs$/],
    ["live-link", /\/live$/], ["workflows-link", /\/$/]] as const) {
    await page.getByTestId(link).click();
    await expect(page).toHaveURL(url);
    await expect(page.getByTestId(link)).toHaveClass(/active/);
  }
  for (const [old, now] of [["/setup", "models"], ["/members", "members"], ["/audit", "audit"], ["/policies", "policies"]]) {
    await page.goto(old);
    await expect(page).toHaveURL(new RegExp(`/settings/${now}$`));
  }
});

test("the sandbox limits are a form, and the network list is offered only where it is enforced", async ({ page }) => {
  await page.goto("/settings/sandbox");
  // the key-less dev server runs workspace code in-process: no network list, and the page says why
  await expect(page.getByTestId("egress-not-enforced")).toContainText("cannot limit which hosts");
  await expect(page.getByLabel("host to allow")).toHaveCount(0);
  await page.getByLabel("Time limit per call (seconds)").fill("45");
  await page.getByRole("button", { name: "Save sandbox settings" }).click();
  await expect(page.getByTestId("toasts")).toContainText("Saved the sandbox settings");
  const file = await (await page.request.get("/api/v1/projects/prj_default/files/sandbox.json")).json();
  expect(JSON.parse(file.content).timeout_s).toBe(45);
  await page.request.put("/api/v1/projects/prj_default/sandbox", { data: {} }); // back to the defaults for other journeys
});

test("default models by purpose: set the judges' model and see what each purpose uses", async ({ page }) => {
  const project = await (await page.request.post("/api/v1/projects", { data: { name: `Models ${Date.now()}` } })).json();
  await page.addInitScript((id) => localStorage.setItem("agentcanvas.project", id), project.id);
  await page.goto("/settings/models");
  const card = page.getByRole("region", { name: "Models by purpose" });
  await expect(card).toContainText("choose a model for judge evaluators");
  // a choice among the models set up to answer, not free text; knowledge bases get embedding models only
  await expect(card.getByLabel("default model for Knowledge embeddings")).toHaveValue("builtin");
  await expect(card.getByLabel("default model for Knowledge embeddings").locator("option", { hasText: "Claude" })).toHaveCount(0);
  await expect(card.getByTestId("models-not-listed").getByRole("link", { name: "Secrets" })).toHaveAttribute("href", "/settings/secrets");
  await card.getByLabel("default model for Judge evaluators").selectOption("anthropic:claude-haiku-4-5");
  await card.getByRole("button", { name: "Save default models" }).click();
  await expect(page.getByTestId("toasts")).toContainText("Saved the default models");
  await expect(card).toContainText("the project's default for judge evaluators");
  await page.request.delete(`/api/v1/projects/${project.id}`);
});

test("the workflow list renames, duplicates and deletes, and finds by name", async ({ page }) => {
  const stamp = Date.now();
  await page.request.post("/api/v1/projects/prj_default/workflows", { data: { name: `Listed ${stamp}` } });
  await page.goto("/");
  await page.getByLabel("search workflows").fill(`Listed ${stamp}`);
  const list = page.getByTestId("workflow-list");
  await expect(list.locator("tr")).toHaveCount(1);

  await page.getByTestId(`workflow-menu-Listed ${stamp}`).click();
  await page.getByRole("menuitem", { name: "Rename…" }).click();
  await answerDialog(page, `Renamed ${stamp}`);
  await page.getByLabel("search workflows").fill(`${stamp}`);
  await expect(list).toContainText(`Renamed ${stamp}`);

  await page.getByTestId(`workflow-menu-Renamed ${stamp}`).click();
  await page.getByRole("menuitem", { name: "Duplicate" }).click();
  await expect(page).toHaveURL(/\/workflows\/wf_/);
  await page.goto("/");
  await page.getByLabel("search workflows").fill(`${stamp}`);
  await expect(list.locator("tr")).toHaveCount(2);

  await page.getByTestId(`workflow-menu-Renamed ${stamp} (copy)`).click();
  await page.getByRole("menuitem", { name: "Delete…" }).click();
  await answerDialog(page);
  await expect(list.locator("tr")).toHaveCount(1);
});

test("the workflow list shows 25 at a time, with pages, and filters by when it changed", async ({ page }) => {
  const stamp = Date.now();
  for (let i = 1; i <= 27; i++) {
    await page.request.post("/api/v1/projects/prj_default/workflows", { data: { name: `Paged ${stamp} ${i}` } });
  }
  await page.goto("/");
  await page.getByLabel("search workflows").fill(`Paged ${stamp}`);
  const list = page.getByTestId("workflow-list");
  await expect(list.locator("tr")).toHaveCount(25);
  await expect(page.getByTestId("workflow-count")).toContainText("27 of");
  await expect(page.getByTestId(`wf-status-Paged ${stamp} 27`)).toHaveText("Draft"); // never published
  const pager = page.getByRole("navigation", { name: "workflow pages" });
  await expect(pager).toContainText("1–25 of 27");
  await pager.getByRole("button", { name: "next page" }).click();
  await expect(list.locator("tr")).toHaveCount(2);
  await expect(pager.getByRole("button", { name: "page 2" })).toHaveAttribute("aria-current", "page");
  await page.getByLabel("changed").selectOption("older"); // all of them were just made: none is older than 30 days
  await expect(page.locator(".empty-state")).toContainText("(changed: Older than 30 days)");
  await expect(pager).toHaveCount(0);
});

test("Runs lists a workflow's conversations and opens one in the editor", async ({ page }) => {
  const wf = await runnableWorkflow(page.request, `Ran ${Date.now()}`);
  const ran = await page.request.post(`/api/v1/workflows/${wf.id}/runs/stream`, { data: { input: {} } });
  expect(ran.ok()).toBeTruthy();
  await page.goto("/runs");
  await page.getByLabel("filter by workflow").selectOption(wf.id);
  const row = page.getByTestId("runs").locator("tbody tr").first();
  await expect(row).toContainText(wf.name);
  await expect(row).toContainText("Editor");
  await row.getByRole("link", { name: wf.name }).click();
  await expect(page).toHaveURL(new RegExp(`/workflows/${wf.id}\\?thread=th_`));
});

test("the editor's History tab lists this workflow's runs and opens one in the Timeline", async ({ page }) => {
  const wf = await runnableWorkflow(page.request, `History ${Date.now()}`);
  const ran = await page.request.post(`/api/v1/workflows/${wf.id}/runs/stream`, { data: { input: {} } });
  const thread = ran.headers()["x-thread-id"];
  await page.goto(`/workflows/${wf.id}`);
  await page.getByRole("tab", { name: "Run history", exact: true }).click();
  const row = page.getByTestId("run-history").locator("tbody tr").first();
  await expect(row).toContainText("Editor");
  await row.click();
  await expect(page.getByRole("tab", { name: "Timeline", exact: true })).toHaveAttribute("aria-selected", "true");
  expect(thread).toMatch(/^th_/);
});

test("every menu of the top bars can be clicked where it is drawn: nothing cuts it off", async ({ page }) => {
  // asked of the page itself: a click by Playwright scrolls a cut-off menu into sight first, which nobody can do by hand
  const reachable = async (what: string) => {
    const lost = await page.evaluate(() => {
      const items = [...document.querySelectorAll<HTMLElement>("[role=menu] [role^=menuitem]")].filter((el) => el.offsetParent !== null || getComputedStyle(el).display !== "none");
      const list = document.querySelector<HTMLElement>("[role=menu]")!.getBoundingClientRect();
      return { count: items.length, lost: items.filter((el) => {
        const r = el.getBoundingClientRect();
        if (r.top + r.height / 2 > list.bottom) return false; // a long menu scrolls by itself
        return !el.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2));
      }).map((el) => el.textContent) };
    });
    expect(lost.count, what).toBeGreaterThan(0);
    expect(lost.lost, what).toEqual([]);
    await page.keyboard.press("Escape");
  };
  const wf = await (await page.request.post("/api/v1/projects/prj_default/workflows", { data: { name: `Menus ${Date.now()}` } })).json();
  for (const width of [1400, 900, 390]) {
    await page.setViewportSize({ width, height: 844 });
    await page.goto("/");
    for (const id of ["nav-more", "project-switcher", "me"]) {
      await page.getByTestId(id).click();
      await reachable(`${id} at ${width}`);
    }
  }
  await page.setViewportSize({ width: 1400, height: 844 });
  await page.goto(`/workflows/${wf.id}`);
  for (const id of ["more-menu", "me"]) {
    await page.getByTestId(id).click();
    await reachable(`${id} in the editor`);
  }
});

test("on a 1024-px laptop the top bar keeps Settings and the person menu in sight, and every link its name", async ({ page }) => {
  await page.setViewportSize({ width: 1024, height: 700 });
  await page.goto("/runs");
  for (const id of ["settings-link", "me", "nav-more", "inbox-link"]) {
    const box = await page.getByTestId(id).boundingBox();
    expect(box && box.x + box.width, id).toBeLessThanOrEqual(1024);
  }
  await expect(page.getByTestId("inbox-link").getByText("Inbox", { exact: true })).toBeVisible();
  await expect(page.getByTestId("runs-link")).toBeHidden(); // no room for it: it is under More
  await page.getByTestId("nav-more").focus();
  await page.keyboard.press("Enter");
  await expect(page.getByTestId("more-wizards-link")).toBeFocused(); // by keyboard, it opens on its first item
  await page.keyboard.press("ArrowDown");
  await expect(page.getByTestId("more-runs-link")).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("nav-more")).toBeFocused();
  await page.getByRole("link", { name: "Settings" }).click();
  await expect(page).toHaveURL(/\/settings/);
});

test("a workflow of another project (from the Inbox, Runs or a link) opens in its own project", async ({ page }) => {
  const stamp = Date.now();
  const project = await (await page.request.post("/api/v1/projects", { data: { name: `Elsewhere ${stamp}` } })).json();
  const wf = await (await page.request.post(`/api/v1/projects/${project.id}/workflows`, { data: { name: `Away ${stamp}` } })).json();
  await page.goto("/");
  await expect(page.getByTestId("project-name")).not.toHaveText(`Elsewhere ${stamp}`);
  await page.goto(`/workflows/${wf.id}`);
  await expect(page).toHaveURL(new RegExp(`/workflows/${wf.id}$`));
  await expect(page.locator(".crumb")).toContainText(`Away ${stamp}`);
  await page.getByRole("link", { name: "AgentCanvas" }).first().click();
  await expect(page.getByTestId("project-name")).toHaveText(`Elsewhere ${stamp}`);
  expect((await page.request.delete(`/api/v1/projects/${project.id}`)).ok()).toBeTruthy();
});

test("an admin stops all runs from Settings, with a reason", async ({ page }) => {
  // F-5. The request is answered here: pressing the real switch would stop the runs of the tests running beside this one.
  let sent: unknown = null;
  await page.route("**/api/v1/org/runs/stop", async (route) => {
    sent = route.request().postDataJSON();
    await route.fulfill({ json: { stopping: ["run_a", "run_b"], cancelled: [] } });
  });
  await page.goto("/settings/organisation");
  await page.getByRole("button", { name: "Stop all runs…" }).click();
  await answerDialog(page, "an agent is looping");
  await expect(page.getByText("Stopping 2 runs")).toBeVisible();
  expect(sent).toEqual({ reason: "an agent is looping" });
});

test("a project's files: download them, see what an import would change, and make a project from them", async ({ page }) => {
  const stamp = Date.now();
  await page.goto("/"); // a project of its own: the default one holds what other tests make
  await page.getByTestId("project-switcher").click();
  await page.getByTestId("new-project").click();
  await answerDialog(page, `Files ${stamp}`);
  await expect(page.getByTestId("project-name")).toHaveText(`Files ${stamp}`);
  const all = (await (await page.request.get("/api/v1/projects")).json()) as { id: string; name: string }[];
  const project = all.find((p) => p.name === `Files ${stamp}`)!.id;
  expect((await page.request.post(`/api/v1/projects/${project}/workflows`, { data: { name: "Greeter" } })).ok()).toBeTruthy();
  await page.goto("/settings/general");
  const downloading = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download the files" }).click();
  const zip = await (await downloading).path();

  await page.getByTestId("project-files-input").setInputFiles({ name: "project.zip", mimeType: "application/zip", buffer: readFileSync(zip) });
  const plan = page.getByTestId("project-files-plan");
  await expect(plan.getByText("Nothing to change", { exact: false })).toBeVisible();
  await expect(plan.getByRole("button", { name: "Import these changes" })).toBeDisabled();

  await plan.getByRole("radio", { name: "As a new project" }).check();
  await expect(plan.getByText("greeter", { exact: true })).toBeVisible();
  await plan.getByLabel("Name of the new project").fill(`Copy ${stamp}`);
  await plan.getByRole("button", { name: "Make the project" }).click();
  await page.getByRole("button", { name: "Open the project" }).click();
  await expect(page.getByTestId("project-name")).toHaveText(`Copy ${stamp}`);
});
