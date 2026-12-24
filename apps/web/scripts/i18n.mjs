#!/usr/bin/env node
/** The web app's message catalogues, checked and extracted (HELP-12; docs/developer/i18n.md).
 *
 *   node scripts/i18n.mjs            check (part of `pnpm lint`, so CI fails on a problem):
 *                                     - text written straight into JSX, or into a visible attribute (title,
 *                                       aria-label, placeholder…), in the migrated files of src/i18n/lint.json;
 *                                     - t("key") / rich("key") / msg("key") naming a key en.json does not have;
 *                                     - keys of en.json nothing uses;
 *                                     - a translation naming a key en.json does not have, or missing one under a
 *                                       `complete` prefix (other missing translations are warnings).
 *   node scripts/i18n.mjs extract    every key the code uses, with where (JSON), for an audit.
 *   node scripts/i18n.mjs missing de the English text of the keys de.json lacks (JSON), to hand to a translator.
 *
 * A line that must keep its text (a honeypot field robots read) says `i18n-ignore` on it or on the line above.
 * The message syntax itself is checked by src/i18n/i18n.test.ts (it parses every message of every catalogue). */
import { readdirSync, readFileSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import { parseSync } from "vite";

const WEB = fileURLToPath(new URL("..", import.meta.url));
const SRC = join(WEB, "src");
const DIR = join(SRC, "i18n");
const MESSAGES = join(DIR, "messages");
const config = JSON.parse(readFileSync(join(DIR, "lint.json"), "utf8"));
const CALLS = new Set(["t", "tr", "rich", "msg"]);
const ATTRS = new Set(config.attributes);
const LETTER = /\p{L}/u;

const catalogue = (locale) => JSON.parse(readFileSync(join(MESSAGES, `${locale}.json`), "utf8"));
const locales = () => readdirSync(MESSAGES).filter((f) => f.endsWith(".json")).map((f) => f.slice(0, -5));

function sources(dir = SRC, out = []) {
  for (const e of readdirSync(dir, { withFileTypes: true })) {
    const p = join(dir, e.name);
    if (e.isDirectory()) sources(p, out);
    else if (/\.tsx?$/.test(e.name) && !/\.test\.tsx?$/.test(e.name) && !e.name.endsWith(".d.ts")) out.push(p);
  }
  return out;
}

const migrated = (file) => {
  const rel = relative(SRC, file).split("\\").join("/");
  return config.migrated.some((m) => (m.endsWith("/") ? rel.startsWith(m) : rel === m));
};

/** Every node of an ESTree, depth first, with its parent. */
function walk(node, visit, parent = null) {
  if (!node || typeof node !== "object") return;
  if (Array.isArray(node)) { for (const n of node) walk(n, visit, parent); return; }
  if (typeof node.type === "string") visit(node, parent);
  for (const [k, v] of Object.entries(node)) {
    if (k !== "parent" && v && typeof v === "object") walk(v, visit, typeof node.type === "string" ? node : parent);
  }
}

/** A string literal, or a branch of a condition, carrying words: what a person would read. */
function wordy(expr) {
  if (!expr) return null;
  if (expr.type === "Literal" && typeof expr.value === "string") return LETTER.test(expr.value) ? expr : null;
  if (expr.type === "TemplateLiteral") return expr.quasis.some((q) => LETTER.test(q.value.cooked ?? q.value.raw)) ? expr : null;
  if (expr.type === "ConditionalExpression") return wordy(expr.consequent) ?? wordy(expr.alternate);
  if (expr.type === "LogicalExpression") return wordy(expr.right);
  if (expr.type === "ParenthesizedExpression") return wordy(expr.expression);
  return null;
}

function scan(file) {
  const code = readFileSync(file, "utf8");
  const lines = code.split("\n");
  const starts = [0];
  for (let i = 0; i < code.length; i++) if (code[i] === "\n") starts.push(i + 1);
  // oxc reports UTF-16 offsets
  const where = (offset) => {
    let lo = 0, hi = starts.length - 1;
    while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (starts[mid] <= offset) lo = mid; else hi = mid - 1; }
    return { line: lo + 1, col: offset - starts[lo] + 1 };
  };
  const ignored = (line) => /i18n-ignore/.test(lines[line - 1] ?? "") || /i18n-ignore/.test(lines[line - 2] ?? "");
  const { program, errors } = parseSync(file, code, { lang: file.endsWith(".tsx") ? "tsx" : "ts" });
  if (errors.length) throw new Error(`${file}: ${errors[0].message}`);
  const usesI18n = /from "(\.\.?\/)+i18n"|from "\.\/index"|from "\.\.\/i18n\/index"/.test(code) || file.startsWith(DIR);
  const keys = [];
  const raw = [];
  const check = migrated(file);
  walk(program, (node, parent) => {
    if (usesI18n && node.type === "CallExpression" && node.callee.type === "Identifier" && CALLS.has(node.callee.name)) {
      const a = node.arguments[0];
      if (a && a.type === "Literal" && typeof a.value === "string") keys.push({ key: a.value, ...where(a.start) });
    }
    if (!check) return;
    let hit = null;
    if (node.type === "JSXText" && LETTER.test(node.value)) hit = { node, text: node.value.trim() };
    else if (node.type === "JSXExpressionContainer" && parent && (parent.type === "JSXElement" || parent.type === "JSXFragment")) {
      const w = wordy(node.expression);
      if (w) hit = { node: w, text: code.slice(w.start, w.end) };
    } else if (node.type === "JSXAttribute" && node.name.type === "JSXIdentifier" && ATTRS.has(node.name.name)) {
      const v = node.value;
      const w = v?.type === "Literal" ? (LETTER.test(String(v.value)) ? v : null) : v?.type === "JSXExpressionContainer" ? wordy(v.expression) : null;
      if (w) hit = { node: w, text: `${node.name.name}=${code.slice(w.start, w.end)}` };
    }
    if (hit) {
      const at = where(hit.node.start);
      if (!ignored(at.line)) raw.push({ ...at, text: hit.text.replace(/\s+/g, " ").slice(0, 80) });
    }
  });
  return { keys, raw };
}

function inventory() {
  const used = new Map();
  const raw = [];
  for (const file of sources()) {
    const rel = relative(WEB, file);
    const found = scan(file);
    for (const k of found.keys) {
      if (!used.has(k.key)) used.set(k.key, []);
      used.get(k.key).push(`${rel}:${k.line}`);
    }
    for (const r of found.raw) raw.push({ file: rel, ...r });
  }
  return { used, raw };
}

function check() {
  const en = catalogue("en");
  const { used, raw } = inventory();
  const errors = [];
  const warnings = [];
  for (const r of raw) errors.push(`${r.file}:${r.line}:${r.col} text not from the catalogue: ${r.text}`);
  for (const [key, at] of used) if (!(key in en)) errors.push(`${at[0]} "${key}" is not in en.json`);
  for (const key of Object.keys(en)) if (!used.has(key)) errors.push(`src/i18n/messages/en.json: "${key}" is not used (delete it, or mark it with msg())`);
  for (const locale of locales().filter((l) => l !== "en")) {
    const own = catalogue(locale);
    for (const key of Object.keys(own)) if (!(key in en)) errors.push(`src/i18n/messages/${locale}.json: "${key}" is not in en.json`);
    const missing = Object.keys(en).filter((k) => !(k in own));
    const required = missing.filter((k) => config.complete.some((p) => k.startsWith(p)));
    for (const key of required) errors.push(`src/i18n/messages/${locale}.json: "${key}" needs a translation (a public page's or an app's)`);
    if (missing.length > required.length) warnings.push(`${locale}: ${missing.length - required.length} messages not translated yet (node scripts/i18n.mjs missing ${locale})`);
  }
  for (const w of warnings) console.warn(`i18n: ${w}`);
  if (errors.length) {
    for (const e of errors) console.error(e);
    console.error(`i18n: ${errors.length} problem(s). See docs/developer/i18n.md.`);
    process.exit(1);
  }
  console.log(`i18n: ${Object.keys(en).length} messages, ${locales().length} languages, ${config.migrated.length} migrated paths: OK`);
}

const [command = "check", arg] = process.argv.slice(2);
if (command === "check") check();
else if (command === "extract") {
  const { used } = inventory();
  console.log(JSON.stringify(Object.fromEntries([...used].sort(([a], [b]) => a.localeCompare(b))), null, 1));
} else if (command === "missing" && arg) {
  const en = catalogue("en");
  const own = locales().includes(arg) ? catalogue(arg) : {};
  console.log(JSON.stringify(Object.fromEntries(Object.entries(en).filter(([k]) => !(k in own))), null, 1));
} else {
  console.error("usage: node scripts/i18n.mjs [check | extract | missing <locale>]");
  process.exit(2);
}
