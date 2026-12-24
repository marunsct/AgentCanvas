/** Business connectors (COMP-1, COMP-3): the apps this server ships (Slack, GitHub, Airtable…), the organisation's
 * set-up of each, and the caller's connection. Used by Settings › Connectors, the palette and the inspector. */
import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import type { AuthorizeOut, ConnectorCatalogueOut, ConnectorDetail, ConnectorSummary } from "../api/generated";
import { confirmDialog } from "../ui/dialog";
import { signInQuestion } from "./connections";
import type { Pickings } from "./OptionPicker";

export const BUSINESS_KEY = ["business-connectors"];
export const businessKey = (id: string) => ["business-connector", id];

export function useBusinessConnectors() {
  return useQuery({ queryKey: BUSINESS_KEY, queryFn: () => apiFetch<ConnectorCatalogueOut>("/connectors") });
}

/** One app with its actions' fields; nothing to fetch until an app is picked. */
export function useBusinessConnector(id: string | undefined) {
  return useQuery({
    queryKey: businessKey(id ?? ""), enabled: Boolean(id && /^[a-z][a-z0-9_]{1,40}$/.test(id)),
    queryFn: () => apiFetch<ConnectorDetail>(`/connectors/${encodeURIComponent(id ?? "")}`),
  });
}

export interface ActionInfo { name: string; title: string; description?: string; effect: "read" | "write"; opt_in?: boolean; input_schema?: Record<string, unknown>; picking?: Pickings }

/** The actions of an app, with their fields when the detail is loaded. */
export const actionsOf = (c: ConnectorSummary | ConnectorDetail | undefined): ActionInfo[] =>
  ((c && "action_details" in c ? c.action_details : c?.actions) ?? []) as unknown as ActionInfo[];

export type Status = "active" | "reconnect" | null | undefined;

/** A connection's state in words. */
export function statusText(status: Status): string {
  return status === "active" ? "connected" : status === "reconnect" ? "expired: connect it again" : "not connected";
}

/** Send the browser to the app's sign-in; it comes back to this page. False when the person chose not to go.
 * `about`: which of the organisation's service connections it is for (its id, or a new one's name and scope). */
export async function connectApp(id: string, service: boolean, about: Record<string, unknown> = {}): Promise<boolean> {
  const out = await apiFetch<AuthorizeOut>(`/connectors/${encodeURIComponent(id)}/authorize`, {
    method: "POST", json: { service, ...about, return_to: location.pathname + location.search },
  });
  const question = signInQuestion(out);
  if (question && !(await confirmDialog({ ...question, confirm: "Continue" }))) return false;
  location.assign(out.authorization_url);
  return true;
}

export interface Field { name: string; title: string; description: string; type: string; required: boolean; ofIds?: boolean }

/** An action's fields, in the order its schema lists them, required ones first. */
export function fieldsOf(action: ActionInfo | undefined): Field[] {
  const schema = (action?.input_schema ?? {}) as { properties?: Record<string, { title?: string; description?: string; type?: unknown; items?: { type?: unknown } }>; required?: string[] };
  const required = new Set(schema.required ?? []);
  const all = Object.entries(schema.properties ?? {}).map(([name, p]) => ({
    name, title: p.title ?? name.replace(/_/g, " "), description: p.description ?? "",
    type: Array.isArray(p.type) ? String(p.type[0]) : String(p.type ?? "string"), required: required.has(name),
    ofIds: (p.items as { type?: unknown } | undefined)?.type === "object",
  }));
  return [...all.filter((f) => f.required), ...all.filter((f) => !f.required)];
}
