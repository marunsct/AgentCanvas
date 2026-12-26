/** Settings › Organisation › General › Limits: server settings the organisation may set for itself. The server's value
 * (an environment variable) is the default and, for local MCP, the rate limits and the audit log, the ceiling. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { apiFetch } from "../api/client";
import type { OrgSettingsOut } from "../api/generated";
import { useCanOrg } from "../api/session";
import { t } from "../i18n";
import { toast } from "../ui/dialog";

type Value = number | boolean | string | string[] | null;
type Own = Record<string, Value>;

/** `kind`: how the server's value limits the organisation's. The operator console labels its ceilings with them. */
export const ROWS: { key: string; label: string; env: string; unit?: string; kind: "switch" | "on" | "lower" | "longer" | "any" | "within" | "level" | "atleast" | "choice" }[] = [
  { key: "allow_local_mcp", label: "Local MCP servers", env: "AGENTCANVAS_ALLOW_LOCAL_MCP", kind: "switch" },
  { key: "approve_own_runs", label: "Approving your own runs", env: "AGENTCANVAS_APPROVE_OWN_RUNS", kind: "switch" },
  { key: "public_run_summaries", label: "Run summary links for anyone", env: "AGENTCANVAS_PUBLIC_RUN_SUMMARIES", kind: "switch" },
  { key: "rate_limit_per_deployment", label: "Calls per deployment", env: "AGENTCANVAS_RATE_LIMIT_PER_DEPLOYMENT", unit: "a minute", kind: "lower" },
  { key: "rate_limit_per_webhook", label: "Calls per webhook", env: "AGENTCANVAS_RATE_LIMIT_PER_WEBHOOK", unit: "a minute", kind: "lower" },
  { key: "rate_limit_per_project", label: "Runs per project", env: "AGENTCANVAS_RATE_LIMIT_PER_PROJECT", unit: "a minute", kind: "lower" },
  { key: "rate_limit_per_share_client", label: "Messages per share-link visitor", env: "AGENTCANVAS_RATE_LIMIT_PER_SHARE_CLIENT", unit: "a minute", kind: "lower" },
  { key: "max_concurrent_runs", label: "Runs at once", env: "AGENTCANVAS_MAX_CONCURRENT_RUNS", unit: "runs at once (more wait in a queue)", kind: "lower" },
  { key: "max_run_seconds", label: "Longest run", env: "AGENTCANVAS_MAX_RUN_SECONDS", unit: "seconds, when a workflow's budget sets no time limit", kind: "lower" },
  { key: "max_token_days", label: "Longest API token lifetime", env: "AGENTCANVAS_MAX_TOKEN_DAYS", unit: "days", kind: "lower" },
  { key: "session_idle_minutes", label: "Sign-in idle time", env: "AGENTCANVAS_SESSION_IDLE_MINUTES", unit: "minutes without use (cookie sessions)", kind: "lower" },
  { key: "session_max_hours", label: "Longest sign-in", env: "AGENTCANVAS_SESSION_MAX_HOURS", unit: "hours after signing in (cookie sessions)", kind: "lower" },
  { key: "audit_retention_days", label: "Audit log kept", env: "AGENTCANVAS_AUDIT_RETENTION_DAYS", unit: "days (0: forever)", kind: "longer" },
  { key: "memory_retention_days", label: "Long-term memories kept", env: "AGENTCANVAS_MEMORY_RETENTION_DAYS", unit: "days (0: forever)", kind: "any" },
  { key: "rotation_reminder_days", label: "Rotation reminder", env: "AGENTCANVAS_ROTATION_REMINDER_DAYS", unit: "days after a secret, API token or deployment key was set (0: none)", kind: "any" },
  { key: "max_actions_per_run", label: "Actions per run", env: "AGENTCANVAS_MAX_ACTIONS_PER_RUN", unit: "e-mails or requests a run may send (0: no limit)", kind: "lower" },
  { key: "action_email_domains", label: "Send email only to", env: "AGENTCANVAS_ACTION_EMAIL_DOMAINS", unit: "domains, e.g. example.com (empty: any)", kind: "within" },
  { key: "mcp_registry", label: "MCP registry browser", env: "AGENTCANVAS_MCP_REGISTRY", kind: "level" },
  { key: "audit_reads", label: "Reads in the audit log", env: "AGENTCANVAS_AUDIT_READS", kind: "atleast" },
  { key: "draft_triggers", label: "Triggers that run a draft", env: "AGENTCANVAS_DRAFT_TRIGGERS", kind: "atleast" },
  { key: "approval_links", get label() { return t("limits.approvalLinks"); }, env: "AGENTCANVAS_APPROVAL_LINKS", kind: "atleast" },
  // SEC-8: the organisation may switch it on, never off when the server has it on
  { key: "encrypt_run_content", label: "Encrypt run content", env: "AGENTCANVAS_ENCRYPT_RUN_CONTENT", kind: "on" },
  { key: "complete_high_risk_records", label: "High-risk releases need a complete record", env: "AGENTCANVAS_COMPLETE_HIGH_RISK_RECORDS", kind: "on" },
  // HELP-12: any of them, whatever the server's
  { key: "default_locale", label: "Language", env: "AGENTCANVAS_DEFAULT_LOCALE", kind: "choice" },
];

/** A choice from the narrowest: the organisation may pick one up to the server's (COMP-2). */
const LEVELS: Record<string, { value: string; label: string }[]> = {
  mcp_registry: [
    { value: "off", label: "off" },
    { value: "approved", label: "approved connectors only" },
    { value: "open", label: "every remote server" },
  ],
  // from the least: the organisation may pick the server's or more (SEC-6a)
  audit_reads: [
    { value: "off", label: "none" },
    { value: "sensitive", label: "sensitive reads (runs, conversations, downloads, exports, tokens)" },
    { value: "all", label: "every read" },
  ],
  // from the loosest: the organisation may pick the server's or a stricter one (N1)
  draft_triggers: [
    { value: "unless_rules", label: "allowed, unless the project has release rules" },
    { value: "no_new", label: "no new ones" },
    { value: "never", label: "none, those there are stop too" },
  ],
  // public pages, approval and result messages, and the app for people who chose none (HELP-12)
  // from the loosest, likewise (AGENTCANVAS_APPROVAL_LINKS)
  approval_links: [
    { value: "decide", get label() { return t("limits.approvalLinks.decide"); } },
    { value: "open", get label() { return t("limits.approvalLinks.open"); } },
    { value: "off", get label() { return t("limits.approvalLinks.off"); } },
  ],
  default_locale: [
    { value: "en", label: "English" },
    { value: "de", label: "Deutsch" },
    { value: "auto", label: "the reader's browser (messages: English)" },
  ],
};

/** A limit as words: "600 a minute", "no limit", "allowed"... */
export const shown = (key: string, v: Value | undefined) =>
  typeof v === "string" ? (LEVELS[key]?.find((l) => l.value === v)?.label ?? v)
    : Array.isArray(v) ? (v.length ? v.join(", ") : "any domain")
    : typeof v === "boolean" ? (key === "encrypt_run_content" || key === "complete_high_risk_records" ? (v ? "on" : "off") : v ? "allowed" : "not allowed")
    : key.endsWith("_days") ? (v === 0 ? (key === "max_token_days" ? "no limit" : key === "rotation_reminder_days" ? "no reminders" : "forever") : `${v} days`)
    : v === 0 ? "no limit" : key.startsWith("max_cost_usd_") ? `${v} USD a ${key.endsWith("_day") ? "day" : "month"}`
    : key === "max_concurrent_runs" ? `${v} at once`
    : key === "max_run_seconds" ? `${v} seconds a run` : key === "max_actions_per_run" ? `${v} a run`
    : key === "session_idle_minutes" ? `${v} minutes` : key === "session_max_hours" ? `${v} hours` : `${v} a minute`;

/** A typed list of domains, as the API takes it (empty: like the server). */
export const domains = (text: string): string[] | null => {
  const list = text.split(/[\s,]+/).map((d) => d.trim().toLowerCase().replace(/^@/, "")).filter(Boolean);
  return list.length ? list : null;
};

export function OrgLimits() {
  const qc = useQueryClient();
  const admin = useCanOrg("admin");
  const q = useQuery({ queryKey: ["org-settings"], queryFn: () => apiFetch<OrgSettingsOut>("/org/settings") });
  const [edits, setEdits] = useState<Own>({}); // only what was changed here: another card saving keeps them
  const save = useMutation({
    mutationFn: (limits: Own) => apiFetch<OrgSettingsOut>("/org/settings", { method: "PUT", json: { limits } }),
    onSuccess: (out) => { qc.setQueryData(["org-settings"], out); setEdits({}); toast("Saved the organisation's limits"); },
  });
  if (!q.data) return null;
  const { server, effective, own } = q.data.limits as unknown as { server: Own; effective: Own; own: Own };
  const draft: Own = { ...own, ...edits };
  const same = (a: Value | undefined, b: Value | undefined) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null);
  const changed = Object.fromEntries(ROWS.filter(({ key }) => !same(draft[key], own[key])).map(({ key }) => [key, draft[key] ?? null]));
  const set = (key: string, v: Value) => setEdits({ ...edits, [key]: v });
  return (
    <section className="settings-card" aria-label="Organisation limits">
      <h2>Limits and policies</h2>
      <p className="muted small">
        The server's value (set by its operator) applies unless this organisation sets its own. An organisation can
        switch local MCP servers or approving your own runs off but not on, lower a rate limit, the longest API
        token lifetime, how long a sign-in lasts or the actions a run may make but not raise them, keep its audit log
        longer but not shorter than the server does, record more reads in it but not fewer, be stricter about triggers that run a draft and approval links in messages but not looser, send e-mail to some of the
        server's domains only, narrow the MCP registry browser (to approved connectors, or off) but not widen it,
        encrypt its runs' content with its own data key or refuse high-risk releases with an incomplete record when the
        server does not already, and choose its language.
      </p>
      <table className="table org-limits">
        <thead><tr><th>Setting</th><th>Server</th><th>This organisation</th><th>Applies now</th></tr></thead>
        <tbody>
          {ROWS.map(({ key, label, env, unit, kind }) => {
            const ceiling = server[key] as number;
            const forbidden = kind === "switch" && server[key] === false;
            return (
              <tr key={key}>
                <td>{label}<div className="muted small"><code>{env}</code></div></td>
                <td>{shown(key, server[key])}</td>
                <td>
                  {kind === "within" ? (
                    <span className="row gap">
                      <DomainsInput label={label} value={draft[key]} disabled={!admin} onChange={(v) => set(key, v)} />
                      <span className="muted small">{unit}</span>
                    </span>
                  ) : kind === "level" ? (
                    <select aria-label={label} value={typeof draft[key] === "string" ? (draft[key] as string) : ""} disabled={!admin}
                      onChange={(e) => set(key, e.target.value || null)}>
                      <option value="">Like the server</option>
                      {LEVELS[key].slice(0, LEVELS[key].findIndex((l) => l.value === server[key]) + 1).map((l) => (
                        <option key={l.value} value={l.value}>{l.label}</option>
                      ))}
                    </select>
                  ) : kind === "choice" ? (
                    <select aria-label={label} value={typeof draft[key] === "string" ? (draft[key] as string) : ""} disabled={!admin}
                      onChange={(e) => set(key, e.target.value || null)}>
                      <option value="">Like the server</option>
                      {LEVELS[key].map((l) => <option key={l.value} value={l.value}>{l.label}</option>)}
                    </select>
                  ) : kind === "atleast" ? (
                    <select aria-label={label} value={typeof draft[key] === "string" ? (draft[key] as string) : ""} disabled={!admin}
                      onChange={(e) => set(key, e.target.value || null)}>
                      <option value="">Like the server</option>
                      {LEVELS[key].slice(Math.max(0, LEVELS[key].findIndex((l) => l.value === server[key]))).map((l) => (
                        <option key={l.value} value={l.value}>{l.label}</option>
                      ))}
                    </select>
                  ) : kind === "on" ? (
                    <select aria-label={label} value={draft[key] === true ? "on" : ""} disabled={!admin || server[key] === true}
                      onChange={(e) => set(key, e.target.value === "on" ? true : null)}>
                      <option value="">{server[key] === true ? "On for every organisation" : "Like the server"}</option>
                      {server[key] !== true && <option value="on">On</option>}
                    </select>
                  ) : kind === "switch" ? (
                    <select aria-label={label} value={draft[key] === false ? "off" : ""} disabled={!admin || forbidden}
                      onChange={(e) => set(key, e.target.value === "off" ? false : null)}>
                      <option value="">{forbidden ? "Not allowed by the server" : "Like the server"}</option>
                      {!forbidden && <option value="off">Not allowed</option>}
                    </select>
                  ) : (
                    <span className="row gap">
                      <input type="number" aria-label={label} placeholder="like the server" disabled={!admin}
                        min={kind === "longer" ? Math.min(ceiling, 1) : kind === "any" ? 0 : 1}
                        max={kind === "lower" && ceiling > 0 ? ceiling : unit?.startsWith("days") ? 3650 : 1_000_000}
                        value={draft[key] == null ? "" : String(draft[key])} style={{ width: 130 }}
                        onChange={(e) => set(key, e.target.value.trim() === "" ? null : Number(e.target.value))} />
                      <span className="muted small">{unit}</span>
                    </span>
                  )}
                </td>
                <td data-testid={`applies-${key}`}>{shown(key, effective[key])}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {admin
        ? <button type="button" className="primary" disabled={save.isPending || Object.keys(changed).length === 0}
            onClick={() => save.mutate(changed)}>Save limits</button>
        : <p className="muted small">Only an admin can change these.</p>}
      {save.error && <p className="error-text small" role="alert">Could not save: {(save.error as Error).message}</p>}
    </section>
  );
}

/** Domains typed as text: kept as typed while typing, read as a list. */
function DomainsInput({ label, value, disabled, onChange }: { label: string; value: Value | undefined; disabled: boolean; onChange: (v: string[] | null) => void }) {
  const [text, setText] = useState(Array.isArray(value) ? value.join(", ") : "");
  useEffect(() => { setText((t) => (JSON.stringify(domains(t)) === JSON.stringify(Array.isArray(value) ? value : null) ? t : Array.isArray(value) ? value.join(", ") : "")); }, [value]);
  return (
    <input aria-label={label} placeholder="like the server" disabled={disabled} value={text} style={{ width: 220 }}
      onChange={(e) => { setText(e.target.value); onChange(domains(e.target.value)); }} />
  );
}
