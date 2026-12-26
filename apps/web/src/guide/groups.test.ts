import { describe, expect, it } from "vitest";
import { parseBlocks, slug } from "../ui/Markdown";
import { GROUPS } from "./groups";

// read, not imported: the web image is built from a few folders, without this file (tests/test_deploy_files.py)
const fs = await import("node:fs" as string);
const MKDOCS: string = fs.readFileSync("../../mkdocs.yml", "utf8");
const FILES = import.meta.glob<string>("../../../../docs/user-guide/*.md", { query: "?raw", import: "default", eager: true });
const PAGES = Object.entries(FILES).map(([path, text]) => ({ page: path.split("/").at(-1)!.slice(0, -3), text }));

describe("the user guide's pages", () => {
  it("has the pages in the documentation site's groups and order", () => {
    const nav = MKDOCS.split("\n  - User guide:\n")[1].split("\n  - Trust pack:")[0];
    const site = [...nav.matchAll(/user-guide\/([a-z-]+)\.md/g)].map((m) => m[1]);
    expect(GROUPS.flatMap((g) => g.pages)).toEqual(site);
    for (const g of GROUPS.slice(0, -1)) expect(nav).toContain(`\n      - ${g.title}:`);
  });

  it("leads every link between pages to a page and a heading that are there", () => {
    expect(PAGES.length).toBeGreaterThan(40);
    const anchors = new Map(PAGES.map((p) => [p.page, new Set(parseBlocks(p.text).flatMap((b) => (b.kind === "h" ? [slug(b.text)] : [])))]));
    const broken = PAGES.flatMap((p) => [...p.text.matchAll(/\]\(([a-z0-9-]*)(?:\.md)?(?:#([\w-]+))?\)/g)]
      .filter(([, to, anchor]) => { const at = anchors.get(to || p.page); return !at || (anchor && !at.has(anchor)); })
      .map((m) => `${p.page}: ${m[0]}`));
    expect(broken).toEqual([]);
  });
});
