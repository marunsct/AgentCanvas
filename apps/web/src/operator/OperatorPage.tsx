/** The operator console (OPS-7b): every organisation on this server, its usage, quotas and status, for the service's
 * operators (AGENTCANVAS_OPERATOR_EMAILS, `operator` on /me). The pages: the organisations (here), one organisation
 * (TenantDetail.tsx) and usage for chargeback (UsageExport.tsx). The API checks every call; the link and the pages
 * are only shown to operators so nobody else meets a wall of 403s. */
import { useInfiniteQuery, useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { Link, NavLink, Outlet, useNavigate } from "react-router";
import { maturaMode, signInEnabled } from "../api/auth";
import { apiFetch } from "../api/client";
import { useT } from "../i18n";
import type { OrgSummary } from "../api/generated";
import { useMe } from "../api/session";
import { PageHeader } from "../ui/PageHeader";
import { QueryStatus } from "../ui/QueryStatus";
import { actIn, listOrgs } from "./api";

/** The console's frame: who may see it, its pages, and which organisation the rest of the app acts in. */
export function OperatorPage() {
  const { me, loaded } = useMe();
  if (!loaded) return <div className="page muted" role="status">Loading…</div>;
  if (!me.operator) {
    return (
      <div className="page" data-testid="operator-refused">
        <PageHeader title="Operator console" />
        <p className="notice">
          Only the operators of this service can open this page: the people whose email is in{" "}
          <code>AGENTCANVAS_OPERATOR_EMAILS</code>. <Link to="/guide/operator">How operators look after organisations</Link>
        </p>
      </div>
    );
  }
  return (
    <div className="page operator-page">
      <div className="settings-layout">
        <nav className="settings-rail" aria-label="operator console">
          <div className="rail-group">
            <span className="rail-heading">Operator console</span>
            <NavLink to="/operator" end data-testid="operator-orgs-link">Organisations</NavLink>
            <NavLink to="/operator/usage" data-testid="operator-usage-link">Usage and chargeback</NavLink>
            <NavLink to="/guide/operator">Guide: running the service</NavLink>
          </div>
          <ActingIn />
        </nav>
        <div className="settings-content"><Outlet /></div>
      </div>
    </div>
  );
}

/** Which organisation the rest of the app works in, and (outside Matura and dev sign-in) moving between the operator's
 * own and those where they have support access. */
function ActingIn() {
  const me = useMe((s) => s.me);
  const orgs = Object.keys(me.memberships);
  const move = useMutation({ mutationFn: actIn });
  const name = (id: string) => me.org_names?.[id] ?? id;
  return (
    <div className="rail-group" data-testid="acting-in">
      <span className="rail-heading">The app works in<small title={me.org_id}>{name(me.org_id)}</small></span>
      {signInEnabled() && !maturaMode() && orgs.length > 1 && (
        <select aria-label="work in organisation" value={me.org_id} disabled={move.isPending}
          onChange={(e) => move.mutate(e.target.value)}>
          {orgs.map((id) => <option key={id} value={id}>{name(id)}</option>)}
        </select>
      )}
      {move.error && <p className="error-text small" role="alert">{(move.error as Error).message}</p>}
    </div>
  );
}

const STATUS: Record<OrgSummary["status"], { label: string; badge: string; title: string }> = {
  active: { label: "active", badge: "ok", title: "in use" },
  suspended: { label: "suspended", badge: "err", title: "suspended by an operator: everything is refused until resumed" },
  deleting: { label: "being deleted", badge: "warn", title: "its admin asked for its deletion; it can still be taken back" },
  deleted: { label: "deleted", badge: "", title: "deleted" },
  closed_in_matura: { label: "closed in Matura", badge: "warn", title: "closed by Matura" },
};

export function StatusBadge({ status }: { status: OrgSummary["status"] }) {
  const s = STATUS[status] ?? { label: status, badge: "", title: status };
  return <span className={`badge ${s.badge}`} title={s.title} data-testid="org-status">{s.label}</span>;
}

/** Every organisation, a page at a time, found by part of its name or id; and a new one. */
export function TenantList() {
  const [typed, setTyped] = useState("");
  const [q, setQ] = useState("");
  const orgs = useInfiniteQuery({
    queryKey: ["operator", "orgs", q],
    initialPageParam: null as string | null,
    queryFn: ({ pageParam }) => listOrgs(q, pageParam),
    getNextPageParam: (last) => last.next ?? undefined,
  });
  const list = orgs.data?.pages.flatMap((p) => p.orgs) ?? [];
  return (
    <>
      <PageHeader title="Organisations"
        description="Every organisation on this server, oldest first. Open one for its members, usage, quotas, suspension and support access. Each look is recorded in that organisation's audit log." />
      <section className="settings-card" aria-label="Organisations">
        <form className="row gap wrap" role="search" onSubmit={(e) => { e.preventDefault(); setQ(typed); }}>
          <input type="search" aria-label="find an organisation" placeholder="Part of a name or id" value={typed}
            maxLength={200} onChange={(e) => setTyped(e.target.value)} style={{ minWidth: 260 }} />
          <button type="submit">Find</button>
          {q && <button type="button" className="small" onClick={() => { setTyped(""); setQ(""); }}>Show all</button>}
        </form>
        <QueryStatus q={orgs} what="the organisations" />
        {orgs.data && list.length === 0 && <p className="empty-state">{q ? `No organisation matches “${q}”.` : "No organisations yet."}</p>}
        {list.length > 0 && (
          <div className="table-scroll">
            <table className="table" data-testid="operator-orgs">
              <thead><tr><th>Organisation</th><th>Status</th><th>Members</th><th>Projects</th><th>Since</th></tr></thead>
              <tbody>
                {list.map((o) => (
                  <tr key={o.id}>
                    <td><Link to={`/operator/orgs/${encodeURIComponent(o.id)}`}>{o.name}</Link><div className="muted small"><code>{o.id}</code></div></td>
                    <td><StatusBadge status={o.status} /></td>
                    <td>{o.members}</td>
                    <td>{o.projects}</td>
                    <td>{new Date(o.created_at).toLocaleDateString()}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {orgs.hasNextPage && (
          <button type="button" disabled={orgs.isFetchingNextPage} onClick={() => void orgs.fetchNextPage()}>
            {orgs.isFetchingNextPage ? "Loading…" : "Load more"}
          </button>
        )}
      </section>
      {!maturaMode() && <NewOrg />}
    </>
  );
}

/** A new organisation with a default project, and its first admin invited (not in Matura mode, where organisations
 * come from Matura). */
function NewOrg() {
  const t = useT();
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [admin, setAdmin] = useState("");
  const create = useMutation({
    mutationFn: () => apiFetch<OrgSummary>("/operator/orgs", { method: "POST", json: { name: name.trim(), admin_email: admin.trim() || null } }),
    onSuccess: (made) => void navigate(`/operator/orgs/${encodeURIComponent(made.id)}`),
  });
  return (
    <section className="settings-card" aria-label="New organisation">
      <h2>New organisation</h2>
      <p className="muted small">It gets a default project. Its first admin joins when they first sign in with this email, verified by the identity provider. {t("operator.tellAdmin")}</p>
      <form className="row gap wrap" onSubmit={(e) => { e.preventDefault(); if (name.trim()) create.mutate(); }}>
        <input aria-label="organisation name" placeholder="Name" required maxLength={200} value={name} onChange={(e) => setName(e.target.value)} />
        <input type="email" aria-label="first admin's email" placeholder="First admin's email (optional)" maxLength={320}
          value={admin} onChange={(e) => setAdmin(e.target.value)} style={{ minWidth: 260 }} />
        <button type="submit" className="primary" disabled={create.isPending || !name.trim()}>Create</button>
      </form>
      {create.error && <p className="error-text small" role="alert">Could not create it: {(create.error as Error).message}</p>}
    </section>
  );
}
