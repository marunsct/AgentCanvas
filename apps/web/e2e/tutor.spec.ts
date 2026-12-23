import { expect, runInput, runOutput, startGuidedBuild, test } from "./fixtures";

// Sprint 9 (FR-X-24): the guided build starts on a ready-to-run workflow and advances as the real workflow changes.

test("guided build starts from home on a ready-to-run workflow and advances with it", async ({ page }) => {
  await page.goto("/");
  await startGuidedBuild(page);
  await expect(page.getByTestId("tutor-step")).toHaveText("Run your first workflow");
  await expect(page.getByTestId("tutor")).toContainText("step 1 of 4");
  await expect(page.getByTestId("node-ask_ai")).toBeVisible(); // the starter: Start → Ask AI → Finish, a model plugged in

  // the first result in the first step
  await page.getByRole("tab", { name: "Run", exact: true }).click();
  await (await runInput(page)).fill('{"question": "What is a graph?"}');
  await page.getByRole("button", { name: "▶ Run" }).click();
  await runOutput(page);
  await expect(page.getByTestId("tutor-step")).toHaveText("Give it another data field");

  await page.getByRole("button", { name: "close the guided build" }).click();
  await expect(page.getByTestId("tutor")).toHaveCount(0);
  await page.reload();
  await expect(page.getByTestId("tutor")).toHaveCount(0); // closed for good
});
