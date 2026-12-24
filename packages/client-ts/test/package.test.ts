// The package as npm would publish it: built, packed, and installed in a plain Node.js project outside this checkout
// (JavaScript, no TypeScript loader, no bundler). Node does not run TypeScript from node_modules, so a package of
// sources would only ever work linked to a checkout. No network: the client has no dependencies.
import { execFileSync } from "node:child_process";
import { cpSync, existsSync, mkdtempSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { delimiter, join, resolve } from "node:path";
import { afterAll, beforeAll, expect, test } from "vitest";

const here = resolve(import.meta.dirname, "..");
const bin = resolve(here, "../../apps/web/node_modules/.bin"); // the web app's TypeScript builds it
const work = mkdtempSync(join(tmpdir(), "agentcanvas-client-"));
const project = join(work, "project");
const env = { ...process.env, PATH: `${bin}${delimiter}${process.env.PATH}`, npm_config_cache: join(work, "cache") };
const run = (cwd: string, command: string, ...args: string[]) => execFileSync(command, args, { cwd, env, encoding: "utf8" });

beforeAll(() => {
  const source = join(work, "client-ts"); // a copy: the build writes dist/
  cpSync(here, source, { recursive: true, filter: (p) => !/node_modules|dist$/.test(p.slice(here.length)) });
  run(source, "npm", "pack", "--silent", "--pack-destination", work);
  const tarball = readdirSync(work).find((f) => f.endsWith(".tgz"));
  expect(tarball).toMatch(/^agentcanvas-client-\d/);
  cpSync(join(here, "test/consumer"), project, { recursive: true });
  run(project, "npm", "install", "--offline", "--no-audit", "--no-fund", "--silent", join(work, tarball!));
}, 120_000);
afterAll(() => rmSync(work, { recursive: true, force: true }));

test("a plain Node.js project imports it from node_modules and calls the API", () => {
  const installed = join(project, "node_modules/@agentcanvas/client");
  expect(existsSync(join(installed, "dist/index.js"))).toBe(true);
  expect(existsSync(join(installed, "src"))).toBe(false);
  expect(JSON.parse(run(project, process.execPath, "main.mjs"))).toEqual({
    version: (JSON.parse(readFileSync(join(here, "package.json"), "utf8")) as { version: string }).version,
    workflow: "Greeter",
    error: "not-found",
    events: ["RUN_STARTED", "RUN_FINISHED"],
  });
});

test.each(["nodenext", "bundler"])("its types work in a TypeScript project (%s)", (moduleResolution) => {
  const module = moduleResolution === "nodenext" ? "nodenext" : "esnext";
  const compilerOptions = { module, moduleResolution, target: "es2022", strict: true, noEmit: true, skipLibCheck: false,
    lib: ["es2022", "dom", "dom.iterable", "dom.asynciterable"], types: [] };
  writeFileSync(join(project, "tsconfig.json"), JSON.stringify({ compilerOptions, include: ["main.mts"] }));
  expect(run(project, "tsc", "-p", ".")).toBe("");
});
