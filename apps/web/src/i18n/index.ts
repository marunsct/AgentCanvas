/** The web app's languages (HELP-12): `t("key", values)` looks a message up in the current language's catalogue
 * (messages/<locale>.json, the format in messages.ts), falling back to English, then to the key itself.
 *
 * - components call `const t = useT()` so they redraw when the language changes; code outside React imports `t`;
 * - `rich("key", { link: <a …/> })` for a message with elements in it (a link, bold text);
 * - `msg("key")` marks a key kept for later (a table of labels) so the lint script finds it.
 *
 * English is bundled; another language's catalogue is fetched when it is chosen. The language comes from the
 * person's preference, else their organisation's default (GET /me); a public page (share link, form, run summary,
 * approval link) takes the one its API answer names. English is the default everywhere, as before. Developers can
 * see every migrated string marked with `localStorage["agentcanvas.locale"] = "pseudo"` and a reload. */
import { createElement, Fragment, type ReactNode } from "react";
import { create } from "zustand";
import en from "./messages/en.json";
import { parse, type Part, pseudo, render } from "./messages";

/** The languages people can choose, with their own names (never translated). */
export const LOCALES = [
  { id: "en", label: "English" },
  { id: "de", label: "Deutsch" },
] as const;
export type Locale = (typeof LOCALES)[number]["id"];
/** `pseudo`: every message accented and bracketed, for developers and the pseudo-locale test. */
export type AnyLocale = Locale | "pseudo";

type Catalogue = Record<string, string>;
const ENGLISH: Catalogue = en;
const loaders: Record<Exclude<AnyLocale, "en">, () => Promise<Catalogue>> = {
  de: () => import("./messages/de.json").then((m) => m.default as Catalogue),
  pseudo: async () => Object.fromEntries(Object.entries(ENGLISH).map(([k, v]) => [k, pseudo(v)])),
};

interface State { locale: AnyLocale; messages: Catalogue }
export const useI18n = create<State>(() => ({ locale: "en", messages: ENGLISH }));

const STORAGE = "agentcanvas.locale";
const parsed = new Map<string, Part[]>();

/** A supported language from a tag ("de-CH" → "de"), else null. */
export function supported(tag: string | null | undefined): AnyLocale | null {
  if (!tag) return null;
  if (tag === "pseudo") return "pseudo";
  const base = tag.toLowerCase().split(/[-_]/)[0];
  return LOCALES.find((l) => l.id === base)?.id ?? null;
}

/** The first of `wanted` (a browser's languages, best first) this app speaks, else null. */
export function negotiate(wanted: readonly string[]): Locale | null {
  for (const w of wanted) {
    const s = supported(w);
    if (s && s !== "pseudo") return s;
  }
  return null;
}

let requested: AnyLocale = "en";

/** Switch the language: fetch its catalogue, set `<html lang>`, redraw the components that use `useT`. Unknown tags
 * mean English. Resolves once the new language shows. */
export async function setLocale(tag: string | null | undefined): Promise<void> {
  const locale = supported(tag) ?? "en";
  requested = locale;
  if (locale === useI18n.getState().locale) { setLang(locale); return; }
  let messages = ENGLISH;
  if (locale !== "en") {
    try { messages = await loaders[locale](); } catch { messages = ENGLISH; } // offline: English beats a blank page
  }
  if (requested !== locale) return; // another choice came while this one loaded
  useI18n.setState({ locale, messages });
  setLang(locale);
}

function setLang(locale: AnyLocale) {
  if (typeof document !== "undefined") document.documentElement.lang = locale === "pseudo" ? "en-XA" : locale;
}

/** The developers' pseudo-locale, when switched on in this browser (see the top of this file). */
export function storedLocale(): AnyLocale | null {
  try { return supported(localStorage.getItem(STORAGE)); } catch { return null; }
}

function lookup(key: string): { parts: Part[]; locale: AnyLocale } {
  const { locale, messages } = useI18n.getState();
  const own = messages[key];
  const src = own ?? ENGLISH[key];
  const where = own !== undefined ? locale : "en";
  if (src === undefined) return { parts: [key], locale: "en" };
  const id = `${where}\u0000${key}`;
  let parts = parsed.get(id);
  if (!parts) {
    try { parts = parse(src); } catch { parts = [src]; }
    parsed.set(id, parts);
  }
  return { parts, locale: where === "pseudo" ? "en" : where };
}

type Values = Record<string, string | number>;

/** The message `key` in the current language, with `values` in its placeholders. */
export function t(key: string, values: Values = {}): string {
  const { parts, locale } = lookup(key);
  return render<string>(parts, values, locale).join("");
}

/** Like `t`, for a message with elements in its placeholders (`{link}` → `<Link…/>`): a node to render. */
export function rich(key: string, values: Record<string, ReactNode | number>): ReactNode {
  const { parts, locale } = lookup(key);
  const out = render<ReactNode>(parts, values as Record<string, ReactNode>, locale);
  if (out.every((p) => typeof p === "string")) return out.join("");
  return out.map((p, i) => createElement(Fragment, { key: i }, p));
}

/** Marks a key used later (a label table): returns it unchanged, and the lint script checks it exists. */
export const msg = (key: string): string => key;

/** `t` for a component: it redraws when the language changes. */
export function useT(): typeof t {
  useI18n((s) => s.locale);
  return t;
}

/** The current language. */
export const currentLocale = (): AnyLocale => useI18n.getState().locale;

/** A public page's language: the one its API answer names (the organisation's, or the visitor's when it lets the
 * browser choose), unless this browser asked for another (the developers' pseudo-locale). */
export const setPageLocale = (tag: string | null | undefined): Promise<void> => setLocale(storedLocale() ?? tag);
