/** The operator API (`/v1/operator`, docs/user-guide/operator.md) as the console uses it: pages of organisations,
 * the usage query, and moving the app into an organisation where the operator has support access. */
import { API_BASE, apiFetch, authFetch, failed } from "../api/client";
import type { OrgSummary, UsageOut } from "../api/generated";

export const PAGE = 100;

/** One page of organisations, oldest first, and the cursor of the next (`X-Next-Cursor`), null after the last. */
export async function listOrgs(q: string, cursor: string | null): Promise<{ orgs: OrgSummary[]; next: string | null }> {
  const params = new URLSearchParams({ limit: String(PAGE) });
  if (q.trim()) params.set("q", q.trim());
  if (cursor) params.set("cursor", cursor);
  const res = await authFetch(`${API_BASE}/operator/orgs?${params}`);
  if (!res.ok) throw await failed(res);
  return { orgs: (await res.json()) as OrgSummary[], next: res.headers.get("x-next-cursor") };
}

export type GroupBy = "org" | "project" | "day";

/** A period of whole UTC days, as typed in two date fields (`until` included). */
export interface Period { since: string; until: string }

/** The first of this month to today, UTC. */
export function thisMonth(now = new Date()): Period {
  const today = now.toISOString().slice(0, 10);
  return { since: `${today.slice(0, 8)}01`, until: today };
}

/** The usage query's parameters: `until` is a whole day, so the API is asked up to the start of the next. */
export function usageQuery(period: Period, groupBy: GroupBy, orgId: string | null, format: "json" | "csv" = "json"): string {
  const end = new Date(`${period.until}T00:00:00Z`);
  end.setUTCDate(end.getUTCDate() + 1);
  const params = new URLSearchParams({
    since: `${period.since}T00:00:00Z`, until: end.toISOString().replace(".000Z", "Z"), group_by: groupBy, format,
  });
  if (orgId) params.set("org_id", orgId);
  return `/operator/usage?${params}`;
}

export function fetchUsage(period: Period, groupBy: GroupBy, orgId: string | null): Promise<UsageOut> {
  return apiFetch<UsageOut>(usageQuery(period, groupBy, orgId));
}

/** Act in another organisation the person belongs to (their support seat, or back to their own): one request that
 * names it makes it their default (`X-Org-Id`, api/deps.py), then the app starts over there. */
export async function actIn(orgId: string): Promise<void> {
  await apiFetch("/me", { headers: { "X-Org-Id": orgId } });
  try {
    localStorage.removeItem("agentcanvas.project"); // that organisation's first project, not this one's
  } catch { /* storage blocked */ }
  location.assign("/");
}

/** Bytes as people read them: 0 B, 12.3 KB, 4.5 MB... */
export function bytes(n: number): string {
  const units = ["B", "KB", "MB", "GB", "TB"];
  let i = 0;
  let v = n;
  while (v >= 1024 && i < units.length - 1) { v /= 1024; i += 1; }
  return i === 0 ? `${v} B` : `${v.toFixed(v < 10 ? 1 : 0)} ${units[i]}`;
}

/** Dollars to the cent; amounts under a cent (a few tokens) to four places, so they do not read as nothing. */
export function usd(n: number): string {
  return `$${n.toFixed(n !== 0 && Math.abs(n) < 0.01 ? 4 : 2)}`;
}
