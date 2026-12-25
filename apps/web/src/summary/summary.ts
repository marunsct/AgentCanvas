/** A run's summary page (HELP-7, `/r/<token>`): a link for anyone opens without signing in; a link for the
 * organisation answers 401 there, and the page signs in and reads it again as a member. */
import type { RunSummaryOut } from "../api/generated";
import { msg, t } from "../i18n";

export const PUBLIC = "/api/v1/run-summaries";

export class SummaryError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

/** The token in `/r/<token>`, or "". */
export function tokenFromPath(pathname: string): string {
  const m = /^\/r\/([A-Za-z0-9_-]{8,200})\/?$/.exec(pathname);
  return m ? m[1] : "";
}

/** The page for anyone; `"sign-in"` when the link is for the organisation's members. */
export async function loadPublic(token: string): Promise<RunSummaryOut | "sign-in"> {
  const res = await fetch(`${PUBLIC}/${encodeURIComponent(token)}`, { credentials: "omit" });
  if (res.status === 401) return "sign-in";
  if (!res.ok) throw new SummaryError(res.status, res.status === 404 ? gone() : t("common.somethingWrong"));
  return (await res.json()) as RunSummaryOut;
}

export const gone = () => t("summary.gone");

/** A run's status and an approval's outcome as the page words them (message keys: `t(STATUS[s])`). */
export const STATUS: Record<string, string> = {
  running: msg("summary.status.running"), success: msg("summary.status.success"), interrupted: msg("summary.status.interrupted"),
  error: msg("summary.status.error"), cancelled: msg("summary.status.cancelled"),
};

export const OUTCOME: Record<string, string> = {
  approved: msg("summary.outcome.approved"), rejected: msg("summary.outcome.rejected"), answered: msg("summary.outcome.answered"),
  waiting: msg("summary.outcome.waiting"), expired: msg("summary.outcome.expired"), cancelled: msg("summary.outcome.cancelled"),
};

/** A value as the page writes it. */
export function shown(value: unknown): string {
  if (value === null || value === undefined) return "";
  return typeof value === "string" ? value : typeof value === "number" || typeof value === "boolean" ? String(value) : JSON.stringify(value, null, 2);
}
