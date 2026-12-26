// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ShownOnce } from "./ShownOnce";

const scrolled = vi.fn();
beforeEach(() => { Element.prototype.scrollIntoView = scrolled; scrolled.mockReset(); });
afterEach(cleanup);

it("comes into view and takes the focus, for each new secret", () => {
  const { rerender } = render(<ShownOnce value="ac_live_1" label="API key" testId="box" />);
  expect(document.activeElement).toBe(screen.getByTestId("box"));
  expect(scrolled).toHaveBeenCalledTimes(1);
  (document.activeElement as HTMLElement).blur();
  rerender(<ShownOnce value="ac_live_1" label="API key" testId="box" />);
  expect(scrolled).toHaveBeenCalledTimes(1); // the page drawn again is not a new secret
  rerender(<ShownOnce value="ac_live_2" label="API key" testId="box" />);
  expect(scrolled).toHaveBeenCalledTimes(2);
  expect(document.activeElement).toBe(screen.getByTestId("box"));
});

it("copies the secret, and says it is shown only once unless it can be seen again", async () => {
  const writeText = vi.fn(async () => undefined);
  Object.assign(navigator, { clipboard: { writeText } });
  const { rerender } = render(<ShownOnce value="ac_live_1" label="API key" testId="box" />);
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "copy API key" })); });
  expect(writeText).toHaveBeenCalledWith("ac_live_1");
  expect(screen.getByTestId("box").textContent).toContain("Shown only this once");
  rerender(<ShownOnce value="https://ac.example/f/1" label="the form's link" testId="box" again />);
  expect(screen.getByTestId("box").textContent).not.toContain("Shown only this once");
});
