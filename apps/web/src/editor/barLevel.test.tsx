// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

let resized: () => void = () => undefined;
vi.stubGlobal("ResizeObserver", class { constructor(cb: () => void) { resized = cb; } observe() {} disconnect() {} });

const { IN_MORE, useBarLevel } = await import("./barLevel");
const { MoreMenu } = await import("./MoreMenu");

/** A bar whose content is 100 px a part; each level takes one part off it. */
let windowWidth = 500;
let extra = 0;
function Bar() {
  const [bar, setBar] = useState<HTMLElement | null>(null);
  const level = useBarLevel(bar);
  return (
    <header data-testid="bar" data-level={level} ref={(el) => {
      if (el) Object.defineProperties(el, {
        clientWidth: { configurable: true, get: () => windowWidth },
        scrollWidth: { configurable: true, get: () => Math.max(windowWidth, 500 + extra - Number(el.dataset.level) * 100) },
      });
      setBar(el);
    }} />
  );
}
const level = () => Number(screen.getByTestId("bar").dataset.level);

afterEach(cleanup);

describe("the top bar on a narrow window", () => {
  it("moves out as much as it must to fit, and takes it back when there is room", async () => {
    render(<Bar />);
    expect(level()).toBe(0);
    windowWidth = 220;
    act(() => resized());
    expect(level()).toBe(3);
    windowWidth = 500;
    act(() => resized());
    expect(level()).toBe(0);
    extra = 150; // its content grew: "Not saved — retrying"
    await act(async () => { screen.getByTestId("bar").append("!"); });
    expect(level()).toBe(2);
  });

  it("offers in More what is no longer on the bar", () => {
    const { rerender } = render(<MemoryRouter><MoreMenu wfId="wf_1" blast={false} simple={false} level={0} pending={2} /></MemoryRouter>);
    expect(screen.getByTestId("more-menu").textContent).not.toContain("2");
    fireEvent.click(screen.getByTestId("more-menu"));
    expect(screen.queryByTestId("evaluation-link")).toBeNull();
    rerender(<MemoryRouter><MoreMenu wfId="wf_1" blast={false} simple={false} level={IN_MORE.history} pending={2} /></MemoryRouter>);
    expect(screen.getByTestId("more-menu").textContent).toContain("2"); // decisions waiting are still seen
    for (const name of [/Undo/, /Redo/, /Inbox/, /Evaluate/, /Commands/, /Tidy/]) expect(screen.getByRole("menuitem", { name })).toBeTruthy();
    expect(screen.getByRole("menuitemradio", { name: /Full mode/ }).getAttribute("aria-checked")).toBe("true");
  });
});
