/** The message format of the catalogues (HELP-12): a small part of ICU MessageFormat, enough for the app's sentences
 * and no dependency.
 *
 * - `{name}`: a value passed by the caller (text, a number, or in `rich` a React element such as a link);
 * - `{count, plural, =0 {none} one {# field} other {# fields}}`: picked by the language's plural rules
 *   (Intl.PluralRules); `=n` matches the number exactly first; `#` is the number;
 * - `{kind, select, chat {Chat} other {Form}}`: picked by the value, `other` when none matches.
 *
 * Every plural and select needs an `other`. Braces are always syntax: a message cannot show a literal `{` or `}`. */

export type Part =
  | string
  | { arg: string }
  | { hash: true }
  | { arg: string; kind: "plural" | "select"; options: Record<string, Part[]> };

export class MessageError extends Error {}

/** A message's parts; throws MessageError on a malformed one (the lint script runs this over every catalogue). */
export function parse(src: string): Part[] {
  let i = 0;
  const fail = (why: string): never => { throw new MessageError(`${why} at ${i} in "${src}"`); };
  const until = (stop: RegExp) => {
    const from = i;
    while (i < src.length && !stop.test(src[i])) i++;
    return src.slice(from, i);
  };
  const space = () => { while (i < src.length && /\s/.test(src[i])) i++; };

  const parts = (inOption: boolean): Part[] => {
    const out: Part[] = [];
    let text = "";
    const flush = () => { if (text) { out.push(text); text = ""; } };
    while (i < src.length) {
      const c = src[i];
      if (c === "}") {
        if (inOption) break;
        fail("an unmatched }");
      }
      if (c === "{") { flush(); out.push(arg()); continue; }
      if (c === "#" && inOption) { flush(); out.push({ hash: true }); i++; continue; }
      text += c;
      i++;
    }
    flush();
    return out;
  };

  const arg = (): Part => {
    i++; // {
    const name = until(/[,}]/).trim();
    if (!/^[A-Za-z_][\w]*$/.test(name)) fail(`a bad placeholder name "${name}"`);
    if (src[i] === "}") { i++; return { arg: name }; }
    if (src[i] !== ",") fail("an unclosed {");
    i++;
    const kind = until(/[,}]/).trim();
    if (kind !== "plural" && kind !== "select") fail(`an unknown kind "${kind}" (plural or select)`);
    if (src[i] !== ",") fail(`a ${kind} without options`);
    i++;
    const options: Record<string, Part[]> = {};
    for (;;) {
      space();
      if (i >= src.length) fail("an unclosed {");
      if (src[i] === "}") { i++; break; }
      const key = until(/[\s{}]/);
      space();
      if (!key || src[i] !== "{") fail(`an option without a {message}`);
      i++;
      options[key] = parts(true);
      if (src[i] !== "}") fail("an unclosed option");
      i++;
    }
    if (!options.other) fail(`a ${kind} without "other"`);
    return { arg: name, kind: kind as "plural" | "select", options };
  };

  return parts(false);
}

/** The placeholder names a message uses (plural and select names included), for the catalogue checks. */
export function placeholders(parts: Part[], into: Set<string> = new Set()): Set<string> {
  for (const p of parts) {
    if (typeof p === "string" || "hash" in p) continue;
    into.add(p.arg);
    if ("options" in p) for (const o of Object.values(p.options)) placeholders(o, into);
  }
  return into;
}

const rules = new Map<string, Intl.PluralRules>();
function pluralRule(locale: string): Intl.PluralRules {
  let r = rules.get(locale);
  if (!r) {
    try { r = new Intl.PluralRules(locale); } catch { r = new Intl.PluralRules("en"); }
    rules.set(locale, r);
  }
  return r;
}

/** The message's pieces with the values in place: strings, and whatever non-text values (elements) were passed. A
 * number is written as it is (`String(n)`): format it with `formatNumber` first when it can be large. */
export function render<V>(parts: Part[], vars: Record<string, V | string | number>, locale: string, hash?: number): (string | V)[] {
  const out: (string | V)[] = [];
  const push = (v: string | V) => {
    if (typeof v === "string" && typeof out[out.length - 1] === "string") out[out.length - 1] += v;
    else out.push(v);
  };
  for (const p of parts) {
    if (typeof p === "string") push(p);
    else if ("hash" in p) push(hash === undefined ? "#" : String(hash));
    else if (!("options" in p)) {
      const v = vars[p.arg];
      push(v === undefined || v === null ? `{${p.arg}}` : typeof v === "number" ? String(v) : (v as string | V));
    } else if (p.kind === "plural") {
      const n = Number(vars[p.arg]);
      const chosen = p.options[`=${n}`] ?? p.options[Number.isFinite(n) ? pluralRule(locale).select(n) : "other"] ?? p.options.other;
      for (const v of render(chosen, vars, locale, n)) push(v);
    } else {
      const chosen = p.options[String(vars[p.arg])] ?? p.options.other;
      for (const v of render(chosen, vars, locale, hash)) push(v);
    }
  }
  return out;
}

const ACCENTED: Record<string, string> = Object.fromEntries(
  [..."abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"].map((c, i) => [c, [..."àƀçđéƒĝĥîĵķļɱñöþǫŕšţûṽŵẋýžÀƁÇĐÉƑĜĤÎĴĶĻṀÑÖÞǪŔŠŢÛṼŴẊÝŽ"][i]]),
);

/** The pseudo-locale's version of an English message: accented letters inside ⟦ ⟧, placeholders and plural syntax
 * kept, so text that skipped the catalogue stands out (plain ASCII) on a page shown in it. */
export function pseudo(src: string): string {
  const parts = parse(src);
  const walk = (ps: Part[]): string => ps.map((p) => {
    if (typeof p === "string") return [...p].map((c) => ACCENTED[c] ?? c).join("");
    if ("hash" in p) return "#";
    if (!("options" in p)) return `{${p.arg}}`;
    return `{${p.arg}, ${p.kind}, ${Object.entries(p.options).map(([k, v]) => `${k} {${walk(v)}}`).join(" ")}}`;
  }).join("");
  return `⟦${walk(parts)}⟧`;
}
