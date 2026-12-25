/** Dates, times, numbers and money in the current language (HELP-12), through the browser's Intl. In English the
 * browser's own conventions apply, as they always did (`toLocaleString()` with no locale): someone reading English
 * in Germany keeps 24.12.2026. Another language uses its own (German: 24.12.2026, 1.234,5). */
import { currentLocale } from "./index";

/** The locale to format with: undefined (the browser's) in English and the pseudo-locale, else the language. */
export function formatLocale(): string | undefined {
  const l = currentLocale();
  return l === "en" || l === "pseudo" ? undefined : l;
}

const date = (v: string | number | Date) => (v instanceof Date ? v : new Date(v));

/** A date and time, e.g. "24/12/2026, 10:30:00" (the browser's) or "24.12.2026, 10:30:00" (German). */
export function formatDateTime(v: string | number | Date, options?: Intl.DateTimeFormatOptions): string {
  return date(v).toLocaleString(formatLocale(), options);
}

/** A date, e.g. "24/12/2026" or with options `{ day: "numeric", month: "short" }` "24 Dec" / "24. Dez.". */
export function formatDate(v: string | number | Date, options?: Intl.DateTimeFormatOptions): string {
  return date(v).toLocaleDateString(formatLocale(), options);
}

/** A time of day, e.g. "10:30:00". */
export function formatTime(v: string | number | Date, options?: Intl.DateTimeFormatOptions): string {
  return date(v).toLocaleTimeString(formatLocale(), options);
}

/** A number with the language's separators: 1,234.5 or 1.234,5. */
export function formatNumber(n: number, options?: Intl.NumberFormatOptions): string {
  return n.toLocaleString(formatLocale(), options);
}

/** An amount of money, e.g. "$1,234.50" or "1.234,50 $". The currency is the amount's own (USD for spending), never
 * the reader's: only how it is written changes. Small amounts keep up to four decimals ("$0.0042"). */
export function formatCurrency(amount: number, currency = "USD", options?: Intl.NumberFormatOptions): string {
  const small = amount !== 0 && Math.abs(amount) < 0.01;
  return new Intl.NumberFormat(formatLocale() ?? "en-US", {
    style: "currency", currency, ...(small ? { maximumFractionDigits: 4 } : {}), ...options,
  }).format(amount);
}
