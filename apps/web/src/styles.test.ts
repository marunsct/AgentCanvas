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

describe("a tick box in a form", () => {
  it("stands beside its words at the left: 'simulated user' and 'red team' were centred alone in the page", () => {
    document.body.innerHTML = `<form class="policy-form"><label id="box" class="row small"><input type="checkbox">simulated user</label>
      <label id="field">Name<input></label></form>`;
    expect(styleOf("#box").flexDirection).toBe("row");
    expect(styleOf("#field").flexDirection).toBe("column"); // a field keeps its label above it
  });
});

describe("keyboard focus", () => {
  it("can be seen on tick boxes and radio buttons, which have no border to colour", () => {
    // jsdom knows no :focus-visible: read which elements the rule that hides the outline is for
    const hides = [...css.matchAll(/^([^\n{]*:focus-visible[^\n{]*)\{ outline: none; \}/gm)].flatMap((m) => m[1].split(/,(?![^(]*\))/)).map((x) => x.replace(":focus-visible", "").trim());
    document.body.innerHTML = `<input id="a" type="checkbox"><input id="b" type="radio"><input id="c">`;
    const hidden = (sel: string) => hides.some((h) => document.querySelector(sel)!.matches(h));
    expect([hidden("#a"), hidden("#b"), hidden("#c")]).toEqual([false, false, true]);
  });
});

describe("keyboard focus on the canvas", () => {
  it("shows on a step and on a connection, though React Flow's own style comes later and hides it", () => {
    const flow: string = fs.readFileSync("node_modules/@xyflow/react/dist/style.css", "utf8");
    // jsdom knows no :focus-visible: a class stands for it (it weighs the same)
    document.head.innerHTML = `<style>${`${css}\n${flow}`.replaceAll(":focus-visible", ".kbd")}</style>`;
    document.body.innerHTML = `<div class="react-flow"><div class="react-flow__node selectable kbd"></div>
      <svg><g class="react-flow__edge selectable kbd"><path id="on" class="react-flow__edge-path"></path></g>
      <g class="react-flow__edge selectable"><path id="off" class="react-flow__edge-path"></path></g></svg></div>`;
    expect(styleOf(".react-flow__node").outline).toContain("3px solid");
    expect(styleOf("#on").strokeWidth).toBe("5px");
    expect(styleOf("#off").strokeWidth).not.toBe("5px");
  });
});

describe("the block palette on a phone", () => {
  it("is as high as its blocks allow: a rule further down made it a strip of 25 px", () => {
    // jsdom applies no media query: the phone's rule has to come after the one it corrects
    const wide = css.indexOf(".editor-left > .palette { flex: 1 1 0;");
    expect(wide).toBeGreaterThan(0);
    expect(css.indexOf("@media (max-width: 700px) { .editor-left > .palette { flex: 0 1 auto; } }")).toBeGreaterThan(wide);
  });
});
