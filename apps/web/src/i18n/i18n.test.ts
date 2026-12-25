// @vitest-environment jsdom
import { act, cleanup, render, screen } from "@testing-library/react";
import { createElement } from "react";
import { afterEach, describe, expect, it } from "vitest";
import de from "./messages/de.json";
import en from "./messages/en.json";
import { currentLocale, negotiate, rich, setLocale, setPageLocale, supported, t, useT } from "./index";
import { formatCurrency, formatDate, formatDateTime, formatNumber } from "./format";
import { MessageError, parse, placeholders, pseudo, render as renderMessage } from "./messages";
import { ago } from "../ui/time";

afterEach(async () => {
  cleanup();
  localStorage.clear();
  await setLocale("en");
});

const catalogues: Record<string, Record<string, string>> = { en, de };

describe("the catalogues (HELP-12)", () => {
  it("parse in every language, with English's keys and placeholders", () => {
    for (const [locale, messages] of Object.entries(catalogues)) {
      for (const [key, text] of Object.entries(messages)) {
        expect(() => parse(text), `${locale} ${key}`).not.toThrow();
        expect(key in en, `${locale} has ${key}, English does not`).toBe(true);
        expect([...placeholders(parse(text))].sort(), `${locale} ${key}`).toEqual([...placeholders(parse(en[key as keyof typeof en]))].sort());
      }
    }
  });
});

describe("the message format", () => {
  const fmt = (src: string, vars: Record<string, string | number>, locale = "en") => renderMessage(parse(src), vars, locale).join("");

  it("fills placeholders, plurals and selects", () => {
    expect(fmt("Hello {name}", { name: "Ada" })).toBe("Hello Ada");
    const rows = "{n, plural, =0 {no rows} one {# row} other {# rows}}";
    expect([0, 1, 2, 1000].map((n) => fmt(rows, { n }))).toEqual(["no rows", "1 row", "2 rows", "1000 rows"]);
    expect(fmt("{kind, select, chat {Chat} other {Form {name}}}", { kind: "x", name: "A" })).toBe("Form A");
    expect(fmt("{a} {missing}", { a: 1 })).toBe("1 {missing}"); // a missing value shows, never crashes
    // the language's own plural rules: Russian has few/many
    expect(fmt("{n, plural, one {# день} few {# дня} many {# дней} other {# дня}}", { n: 5 }, "ru")).toBe("5 дней");
  });

  it("refuses malformed messages", () => {
    for (const bad of ["a } b", "{name", "{n, plural, one {x}}", "{n, ordinal, other {x}}", "{1x}", "{n, select, a b}"]) {
      expect(() => parse(bad), bad).toThrow(MessageError);
    }
  });

  it("keeps placeholders and syntax in the pseudo-locale, and marks the words", () => {
    const p = pseudo("{n, plural, one {# row} other {# rows}} in {file}");
    expect(p).toBe("⟦{n, plural, one {# ŕöŵ} other {# ŕöŵš}} îñ {file}⟧");
    expect(fmt(p, { n: 2, file: "a.csv" })).toBe("⟦2 ŕöŵš îñ a.csv⟧");
  });
});

describe("the current language", () => {
  it("is English by default, and t falls back to English, then to the key", async () => {
    expect(currentLocale()).toBe("en");
    expect(document.documentElement.lang).toBe("en");
    expect(t("nav.inbox")).toBe("Inbox");
    expect(t("summary.hidden", { n: 1 })).toBe("1 field is left out of this summary. ");
    await setLocale("de-CH");
    expect(currentLocale()).toBe("de");
    expect(document.documentElement.lang).toBe("de");
    expect(t("nav.inbox")).toBe("Posteingang");
    expect(t("summary.hidden", { n: 2 })).toBe("2 Felder fehlen in dieser Zusammenfassung. ");
    expect(t("no.such.key")).toBe("no.such.key");
    await setLocale("fr"); // not spoken here: English
    expect(currentLocale()).toBe("en");
  });

  it("picks the browser's first spoken language", () => {
    expect(negotiate(["fr-FR", "de-AT", "en"])).toBe("de");
    expect(negotiate(["fr", "es"])).toBeNull();
    expect(supported("pseudo")).toBe("pseudo");
    expect(negotiate(["pseudo"])).toBeNull(); // never chosen by a browser
  });

  it("redraws components that use useT, and renders rich messages with elements", async () => {
    function Probe() {
      const tt = useT();
      return createElement("p", { "data-testid": "probe" }, tt("nav.inbox"), " ",
        rich("app.summaryLink", { link: createElement("a", { href: "/r/x" }, "/r/x") }));
    }
    render(createElement(Probe));
    expect(screen.getByTestId("probe").textContent).toBe("Inbox Summary link (for your organisation, 30 days): /r/x");
    await act(() => setLocale("de"));
    expect(screen.getByTestId("probe").textContent).toBe("Posteingang Link zur Zusammenfassung (für Ihre Organisation, 30 Tage): /r/x");
    expect(screen.getByRole("link").getAttribute("href")).toBe("/r/x");
  });

  it("lets a developer's choice in this browser win on public pages", async () => {
    localStorage.setItem("agentcanvas.locale", "pseudo");
    await setPageLocale("de");
    expect(currentLocale()).toBe("pseudo");
    expect(document.documentElement.lang).toBe("en-XA");
    expect(t("nav.inbox")).toBe("⟦Îñƀöẋ⟧");
    localStorage.clear();
    await setPageLocale("de");
    expect(currentLocale()).toBe("de");
  });
});

describe("dates, numbers and money", () => {
  const when = new Date("2026-12-24T10:30:00Z");

  it("are the browser's own in English, as before", () => {
    expect(formatDateTime(when)).toBe(when.toLocaleString());
    expect(formatDate(when)).toBe(when.toLocaleDateString());
    expect(formatNumber(1234.5)).toBe((1234.5).toLocaleString());
    expect(formatCurrency(1234.5)).toBe("$1,234.50");
    expect(formatCurrency(0.0042)).toBe("$0.0042");
    expect(ago(when.getTime() - 3 * 3600_000, when.getTime())).toBe("3 hours ago");
  });

  it("follow the language once one is chosen", async () => {
    await setLocale("de");
    expect(formatNumber(1234.5)).toBe("1.234,5");
    const plain = (x: string) => x.replace(/\u00a0/g, " "); // Intl puts a no-break space before the symbol
    expect(plain(formatCurrency(1234.5))).toBe("1.234,50 $");
    expect(formatDate(when, { timeZone: "UTC" })).toBe("24.12.2026");
    expect(plain(formatCurrency(10, "EUR"))).toBe("10,00 €");
    expect(ago(when.getTime() - 3 * 3600_000, when.getTime())).toBe("vor 3 Stunden");
    expect(ago(when.getTime() - 86400_000, when.getTime())).toBe("gestern");
  });
});
