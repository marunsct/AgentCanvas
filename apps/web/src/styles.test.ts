// @vitest-environment jsdom
/** Rules of styles.css that another rule once beat. */
import { afterEach, beforeEach, describe, expect, it } from "vitest";

const fs = await import("node:fs" as string); // vitest empties an imported stylesheet
const css: string = fs.readFileSync("src/styles.css", "utf8");

beforeEach(() => { document.head.innerHTML = `<style>${css}</style>`; });
afterEach(() => { document.head.innerHTML = ""; document.body.innerHTML = ""; });

const styleOf = (selector: string) => getComputedStyle(document.querySelector(selector) as Element);

describe("a card's name and the numbers of its last run", () => {
  it("stay on one line: the second one lay over the port labels", () => {
    document.body.innerHTML = `<div class="widget"><div class="subtitle"><span class="node-name">a_long_name</span><span class="metrics">1.2k tok</span></div></div>`;
    expect(styleOf(".subtitle").whiteSpace).toBe("nowrap");
    expect(styleOf(".node-name").textOverflow).toBe("ellipsis");
  });
});

describe("link buttons in a row", () => {
  it("have a gap in a table's actions: Trajectory and Delete ran together", () => {
    document.body.innerHTML = `<table class="table"><tbody><tr><td class="actions">
      <button class="link small">Trajectory</button><button id="del" class="link small">Delete</button></td></tr></tbody></table>`;
    expect(styleOf("#del").marginLeft).toBe("16px");
  });

  it("are as wide as they need in the trajectory: the names were pushed right and cut", () => {
    document.body.innerHTML = `<div class="trajectory-row"><div class="row gap"><button class="link trajectory-toggle">▸</button>
      <button class="link trajectory-label">Classify</button></div></div>`;
    expect(styleOf(".trajectory-toggle").width).toBe("18px");
    expect(styleOf(".trajectory-label").width).toBe("auto");
  });
});
