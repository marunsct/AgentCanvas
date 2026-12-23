// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it } from "vitest";
import { TabList, TabPanel } from "./Tabs";

afterEach(cleanup);

function Example() {
  const [tab, setTab] = useState<"a" | "b" | "c">("a");
  return (
    <>
      <TabList prefix="t" label="Panels" value={tab} onChange={setTab}
        tabs={[{ id: "a", label: "Alpha" }, { id: "b", label: "Beta" }, { id: "c", label: "Gamma" }]} />
      <TabPanel prefix="t" id={tab}>{tab} body</TabPanel>
    </>
  );
}

describe("TabList", () => {
  it("ties each tab to its panel and keeps only the selected tab in the Tab order", () => {
    render(<Example />);
    const alpha = screen.getByRole("tab", { name: "Alpha" });
    const panel = screen.getByRole("tabpanel", { name: "Alpha" }); // the panel is named by its tab
    expect(alpha.getAttribute("aria-controls")).toBe(panel.id);
    expect(alpha.tabIndex).toBe(0);
    expect(screen.getByRole("tab", { name: "Beta" }).tabIndex).toBe(-1);
  });

  it("moves with the arrow keys, Home and End, wrapping around", async () => {
    render(<Example />);
    const list = screen.getByRole("tablist", { name: "Panels" });
    const selected = () => screen.getByRole("tab", { selected: true }).textContent;
    fireEvent.keyDown(list, { key: "ArrowRight" });
    expect(selected()).toBe("Beta");
    expect(screen.getByRole("tabpanel").textContent).toBe("b body");
    fireEvent.keyDown(list, { key: "End" });
    expect(selected()).toBe("Gamma");
    fireEvent.keyDown(list, { key: "ArrowRight" });
    expect(selected()).toBe("Alpha");
    fireEvent.keyDown(list, { key: "ArrowLeft" });
    expect(selected()).toBe("Gamma");
    fireEvent.keyDown(list, { key: "Home" });
    expect(selected()).toBe("Alpha");
    await act(async () => { await new Promise((r) => requestAnimationFrame(r)); });
    expect(document.activeElement?.textContent).toBe("Alpha"); // focus follows the selection
  });
});
