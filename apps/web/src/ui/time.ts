/** "3 min ago", "yesterday", "12 Mar": how long ago, for lists (the exact time goes in a title on hover). In the
 * current language (i18n/), English as before. */
import { t } from "../i18n";
import { formatDate, formatDateTime } from "../i18n/format";

export function ago(when: string | number | Date, now: number = Date.now()): string {
  const ms = new Date(when).getTime();
  if (Number.isNaN(ms)) return "";
  const s = Math.round((now - ms) / 1000);
  if (s < 45) return t("time.justNow");
  if (s < 90) return t("time.minuteAgo");
  const m = Math.round(s / 60);
  if (m < 60) return t("time.minutesAgo", { n: m });
  const h = Math.round(m / 60);
  if (h < 24) return t("time.hoursAgo", { n: h });
  const d = Math.round(h / 24);
  if (d === 1) return t("time.yesterday");
  if (d < 7) return t("time.daysAgo", { n: d });
  const date = new Date(ms);
  const sameYear = date.getFullYear() === new Date(now).getFullYear();
  return formatDate(date, { day: "numeric", month: "short", ...(sameYear ? {} : { year: "numeric" }) });
}

export const exact = (when: string | number | Date) => formatDateTime(when);
