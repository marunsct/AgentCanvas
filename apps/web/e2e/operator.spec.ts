import { answerDialog, expect, test } from "./fixtures";

// OPS-7b: the service's operator (the development admin is one here: playwright.config.ts lists dev@localhost) opens
// the operator console from their menu, makes an organisation, caps it, suspends and resumes it, and reads usage.

test("an operator makes an organisation, caps it, suspends and resumes it, and reads its usage", async ({ page }) => {
  const name = `E2E Co ${Date.now()}`;
  await page.goto("/");
  await page.getByTestId("me").click();
  await page.getByTestId("operator-link").click();
  await expect(page).toHaveURL(/\/operator$/);
  await expect(page.getByTestId("operator-orgs")).toBeVisible();

  await page.getByLabel("organisation name").fill(name);
  await page.getByLabel("first admin's email").fill("first-admin@example.com");
  await page.getByRole("button", { name: "Create" }).click();
  await expect(page.getByRole("heading", { level: 1 })).toContainText(name);
  await expect(page.getByTestId("operator-members")).toContainText("first-admin@example.com");

  await page.getByLabel("Runs at once").fill("3");
  await page.getByRole("button", { name: "Save ceilings" }).click();
  await expect(page.getByTestId("limit-max_concurrent_runs")).toHaveText("3 at once");

  await page.getByRole("button", { name: "Suspend…" }).click();
  await answerDialog(page, "end-to-end test");
  await expect(page.getByTestId("suspended")).toContainText("end-to-end test");
  await expect(page.getByTestId("org-status")).toHaveText("suspended");
  await page.getByRole("button", { name: "Resume" }).click();
  await answerDialog(page);
  await expect(page.getByTestId("suspended")).toHaveCount(0);

  await page.getByRole("link", { name: "Usage", exact: true }).click();
  await expect(page.getByText("One organisation only")).toBeVisible();
  await expect(page.getByText("Nothing was used in this period.")).toBeVisible();
  await page.getByTestId("operator-orgs-link").click();
  await page.getByLabel("find an organisation").fill(name);
  await page.getByRole("button", { name: "Find" }).click();
  await expect(page.getByTestId("operator-orgs").locator("tbody tr")).toHaveCount(1);
});
