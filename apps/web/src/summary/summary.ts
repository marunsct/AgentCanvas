/** A run's summary page (HELP-7, `/r/<token>`): a link for anyone opens without signing in; a link for the
 * organisation answers 401 there, and the page signs in and reads it again as a member. */
import type { RunSummaryOut } from "../api/generated";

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
  if (!res.ok) throw new SummaryError(res.status, res.status === 404 ? GONE : "Something went wrong. Please try again.");
  return (await res.json()) as RunSummaryOut;
}

export const GONE = "This link does not open: it was revoked or it expired. Ask whoever sent it for a new one.";

export const STATUS: Record<string, string> = {
  running: "Still running", success: "Finished", interrupted: "Waiting for a decision", error: "Failed", cancelled: "Stopped",
};

export const OUTCOME: Record<string, string> = {
  approved: "Approved", rejected: "Rejected", answered: "Answered", waiting: "Waiting", expired: "Expired", cancelled: "Cancelled",
};

/** A value as the page writes it. */
export function shown(value: unknown): string {
  if (value === null || value === undefined) return "";
  return typeof value === "string" ? value : typeof value === "number" || typeof value === "boolean" ? String(value) : JSON.stringify(value, null, 2);
}
