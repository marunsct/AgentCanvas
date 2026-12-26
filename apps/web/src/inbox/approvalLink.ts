/** Approve and Deny links from approval notifications (F-9): the public API the confirmation page calls. The link's
 * token is the capability; it travels in the address's fragment (`/approve#<token>`), which never reaches a server, and
 * in the body of POSTs, never in an address. */
import { API_BASE } from "../api/client";
import { t } from "../i18n";

// typed here until the generated API types are regenerated
export interface LinkInfo {
  interrupt_id: string;
  action: "approve" | "deny";
  expires_at: string;
  // what the item is about: only for a link that decides (`sign_in` false); after signing in, the Inbox says it
  kind: string | null;
  status: "pending" | "decided" | "expired" | "cancelled" | string | null;
  workflow_name: string | null;
  project_name: string | null;
  step: string | null;
  deciders: string | null;
  recipient: string | null;
  decided_at: string | null;
  sign_in: boolean;
  why_sign_in: string | null;
  inbox_path: string;
  locale?: string; // the page's language (HELP-12): the organisation's default, or the reader's when it is "auto"
}

export class LinkError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

/** The token after `#` in the page's address. A cut or mangled one is given as it is: the server says it is not valid. */
export function tokenFromHash(hash: string = location.hash): string {
  const token = hash.replace(/^#/, "").replace(/^t=/, "").trim();
  try {
    return decodeURIComponent(token).trim();
  } catch {
    return token; // "%zz" is no encoding: throwing here left a blank page
  }
}

/** The Inbox item a token names, read from its (unsecret, signed) body: a link that no longer works can still lead
 * to the item. */
export function itemOf(token: string): string | null {
  try {
    const body = token.split(".")[0].replace(/-/g, "+").replace(/_/g, "/");
    const data = JSON.parse(atob(body + "=".repeat((4 - (body.length % 4)) % 4))) as { i?: unknown };
    return typeof data.i === "string" && /^[\w-]+$/.test(data.i) ? data.i : null;
  } catch {
    return null;
  }
}

async function post<T>(path: string, json: unknown): Promise<T> {
  const res = await fetch(`${API_BASE}/approval-links/${path}`, {
    method: "POST", credentials: "omit", headers: { "content-type": "application/json" }, body: JSON.stringify(json),
  });
  if (!res.ok) {
    const body = (await res.json().catch(() => ({}))) as { detail?: unknown };
    throw new LinkError(res.status, typeof body.detail === "string" ? body.detail : t("approve.http", { status: res.status }));
  }
  return (await res.json()) as T;
}

/** What a link is for. Changes nothing. */
export const inspectLink = (token: string) => post<LinkInfo>("inspect", { token });

/** Decide with a link sent to one person. */
export const decideByLink = (token: string, reason?: string) =>
  post<{ run_id: string; action: string }>("decision", { token, ...(reason ? { reason } : {}) });
