/** Settings › Organisation › Security › Due for rotation (SEC-7b): stored project secrets, API tokens and deployment
 * keys older than the organisation's rotation reminder (a secret may have its own period). Names and dates only;
 * nothing is rotated or revoked here. Admins only, like everyone's tokens. */
import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import { useCanOrg } from "../api/session";
import { QueryStatus } from "../ui/QueryStatus";
import { ago } from "../ui/time";

export interface RotationItem {
  kind: "secret" | "token" | "deployment_key";
  id: string;
  name: string;
  since: string;
  due_at: string;
  project_name?: string | null;
  environment?: string | null;
  workflow_name?: string | null;
  email?: string | null;
  prefix?: string | null;
}

const KIND: Record<RotationItem["kind"], string> = { secret: "Secret", token: "API token", deployment_key: "Deployment key" };

/** Where an item lives, in words: its project (and environment), its deployment, or whose token it is. */
export function whereOf(i: RotationItem): string {
  if (i.kind === "token") return i.email ? `${i.email}'s token` : "a token";
  const env = i.environment ? ` · ${i.environment}` : "";
  return i.kind === "deployment_key" ? `${i.workflow_name ?? "a deployment"} in ${i.project_name ?? "a project"}${env}` : `${i.project_name ?? "a project"}${env}`;
}

export function RotationDue() {
  const admin = useCanOrg("admin");
  const q = useQuery({
    queryKey: ["rotation-due"], enabled: admin,
    queryFn: () => apiFetch<{ days: number; items: RotationItem[] }>("/org/rotation"),
  });
  if (!admin) return null;
  const items = Array.isArray(q.data?.items) ? q.data.items : [];
  return (
    <section aria-label="Due for rotation">
      <h3>Due for rotation</h3>
      <QueryStatus q={q} what="what is due for rotation" />
      {q.data && (
        <p className="muted small">
          {q.data.days
            ? `Secrets, API tokens and deployment keys set more than ${q.data.days} days ago (Limits › Rotation reminder), and secrets past their own period.`
            : "No rotation reminder is set for the organisation (Limits › Rotation reminder): only secrets with a period of their own are listed."}
          {" "}Replace each one, then revoke or delete the old one.
        </p>
      )}
      {q.data && items.length === 0 && <p className="empty-state">Nothing is due.</p>}
      {items.length > 0 && (
        <table className="table">
          <thead><tr><th>What</th><th>Name</th><th>Where</th><th>Set</th></tr></thead>
          <tbody>
            {items.map((i) => (
              <tr key={`${i.kind}-${i.id}`} data-testid={`due-${i.kind}-${i.name}`}>
                <td>{KIND[i.kind]}</td>
                <td><code>{i.name}</code>{i.prefix && <span className="muted small"> {i.prefix}…</span>}</td>
                <td>{whereOf(i)}</td>
                <td title={new Date(i.since).toLocaleString()}>{ago(i.since)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
