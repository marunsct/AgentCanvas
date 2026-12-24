// Sandbox child for JavaScript code steps: run ONE workspace function and exit (the counterpart of child.py).
//
//   node --permission --allow-fs-read=<workspace> ... child.mjs scripts.enrich:run
//        < {"state": {...}, "config": {...}|null}   > {"ok": true, "update": {...}}
//
// `scripts.enrich:run` is the file scripts/enrich.mjs under the working directory (the workspace root) and its export
// `run`, or its default export when that is a function named `run`. The function gets the run's data (and a custom
// step's config) and returns the fields to update, sync or async. Whatever the code prints goes to stderr, so stdout
// carries only the result line. Node.js's permission model (the flags `runners.node_flags` sets) keeps the code to
// reading the workspace: no writing files, no programs, workers or native addons; the sandbox gives it no network.
// Node.js built-ins only: it runs in any image with Node.js 22.13 or later.

import path from "node:path";
import { pathToFileURL } from "node:url";
import { format } from "node:util";

const resultOut = process.stdout.write.bind(process.stdout);
const toStderr = (...args) => process.stderr.write(`${format(...args)}\n`);
for (const name of ["log", "info", "debug", "warn", "error", "trace", "dir", "table"]) console[name] = toStderr;
process.stdout.write = (chunk, ...rest) => process.stderr.write(chunk, ...rest); // stray writes cannot fake a result

const MODULE = /^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*$/;
const NAME = /^[A-Za-z_][A-Za-z0-9_]*$/;

async function readStdin() {
  const chunks = [];
  for await (const chunk of process.stdin) chunks.push(chunk);
  return Buffer.concat(chunks).toString("utf8");
}

async function load(importPath) {
  const [module, attr, ...extra] = String(importPath ?? "").split(":");
  if (extra.length || !MODULE.test(module ?? "") || !NAME.test(attr ?? "")) {
    throw new Error(`'${importPath}' is not a workspace function (scripts.<file>:<function>)`);
  }
  const root = process.cwd();
  const file = path.join(root, ...module.split(".")) + ".mjs";
  if (!file.startsWith(root + path.sep)) throw new Error(`workspace module '${module}' not found`);
  let mod;
  try {
    mod = await import(pathToFileURL(file).href);
  } catch (err) {
    if (err?.code === "ERR_MODULE_NOT_FOUND" && String(err?.message).includes(file)) {
      throw new Error(`workspace module '${module}' not found (${module.replaceAll(".", "/")}.mjs)`);
    }
    throw err;
  }
  let fn = mod[attr];
  if (typeof fn !== "function" && typeof mod.default === "function" && mod.default.name === attr) fn = mod.default;
  if (typeof fn !== "function") throw new Error(`'${attr}' is not a function exported by ${module}.mjs`);
  return fn;
}

function json(value) {
  return JSON.stringify(value, (_key, v) => (typeof v === "bigint" ? v.toString() : v));
}

function finish(body, code) {
  resultOut(`${body}\n`, () => process.exit(code));
}

async function main() {
  try {
    const payload = JSON.parse((await readStdin()) || "{}");
    if ("event" in payload || "tool_args" in payload) {
      throw new Error("JavaScript runs code steps only; event handlers and tools are Python");
    }
    const fn = await load(process.argv[2]);
    const state = payload.state ?? {};
    const config = payload.config ?? null;
    const result = await (config === null ? fn(state) : fn(state, config));
    if (result !== null && result !== undefined && (typeof result !== "object" || Array.isArray(result))) {
      throw new TypeError(`a script must return an object of field updates, got ${Array.isArray(result) ? "array" : typeof result}`);
    }
    finish(json({ ok: true, update: result ?? {}, events: [] }), 0);
  } catch (err) {
    const name = err?.name ?? "Error";
    const message = err?.message ?? String(err);
    const trace = String(err?.stack ?? "").split("\n").slice(0, 8).join("\n");
    finish(json({ ok: false, error: `${name}: ${message}`, trace }), 1);
  }
}

main();
