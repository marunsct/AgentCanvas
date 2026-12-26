/** Home's list of the project's workflows: a compact table, 25 at a time, found by name, filtered by when it
 * changed, sorted; per workflow whether it is live, its last run and its triggers; open, rename, duplicate or delete. */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, LayoutGrid, MoreHorizontal } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { apiFetch } from "../api/client";
import { useWorkflows } from "../api/queries";
import { useCan } from "../api/session";
import { confirmDialog, promptDialog, toast } from "../ui/dialog";
import { Menu } from "../ui/Menu";
import { QueryStatus } from "../ui/QueryStatus";
import { Table } from "../ui/Table";
import { ago, exact } from "../ui/time";
import { useDebounced } from "../ui/useDebounced";
import { EmptyState } from "../ui/EmptyState";
import { Badge } from "../ui/Badge";
import { CHANGED, type Changed, listPage, listParams, pageNumbers, type Sort } from "./workflowList";
import { publishState, runState, triggerBadges, useLive } from "./live";

export function WorkflowList() {
  const workflows = useWorkflows();
  const live = useLive(); // the status columns: a failure leaves them empty, the list still works
  const status = useMemo(() => new Map((live.data ?? []).map((w) => [w.id, w])), [live.data]);
  const canBuild = useCan("builder");
  const qc = useQueryClient();
  const navigate = useNavigate();
  // kept in the address, so Back from a workflow comes back to the same page of the same list
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState(params.get("q") ?? "");
  const [sort, setSort] = useState<Sort>(params.get("sort") === "name" ? "name" : "updated");
  const [changed, setChanged] = useState<Changed>(CHANGED.find((c) => c.id === params.get("changed"))?.id ?? "any");
  const [page, setPage] = useState(Math.max(1, Number(params.get("page")) || 1));
  const kept = listParams(useDebounced(q, 300), sort, changed, page);
  const now = useRef(params);
  now.current = params;
  useEffect(() => { // the address's other parameters stay
    const next = new URLSearchParams(now.current);
    for (const k of ["q", "sort", "changed", "page"]) next.delete(k);
    new URLSearchParams(kept).forEach((v, k) => next.set(k, v));
    if (next.toString() !== now.current.toString()) setParams(next, { replace: true });
  }, [kept, setParams]);
  const refresh = () => { void qc.invalidateQueries({ queryKey: ["workflows"] }); void qc.invalidateQueries({ queryKey: ["live"] }); };
  const act = useMutation({
    mutationFn: async ({ kind, id, name }: { kind: "rename" | "duplicate" | "delete"; id: string; name?: string }) => {
      if (kind === "rename") return apiFetch(`/workflows/${id}`, { method: "PATCH", json: { name } });
      if (kind === "duplicate") return apiFetch<{ id: string }>(`/workflows/${id}/duplicate`, { method: "POST", json: {} });
      return apiFetch(`/workflows/${id}`, { method: "DELETE" });
    },
    onSuccess: (out, { kind, name }) => {
      refresh();
      if (kind === "rename") toast(`Renamed to ${name}`);
      if (kind === "delete") toast(`Deleted ${name}`);
      if (kind === "duplicate") { toast("Duplicated"); navigate(`/workflows/${(out as { id: string }).id}`); }
    },
  });
  const view = useMemo(() => listPage(workflows.data?.items ?? [], { q, changed, sort, page }), [workflows.data, q, changed, sort, page]);
  const filtered = q.trim() !== "" || changed !== "any";

  return (
    <section aria-label="Workflows">
      <div className="row gap list-tools">
        <input type="search" placeholder="Search workflows" aria-label="search workflows" value={q}
          onChange={(e) => { setQ(e.target.value); setPage(1); }} />
        <select aria-label="changed" value={changed} onChange={(e) => { setChanged(e.target.value as Changed); setPage(1); }}>
          {CHANGED.map((c) => <option key={c.id} value={c.id}>{c.id === "any" ? "Changed: any time" : c.label}</option>)}
        </select>
        <select aria-label="sort workflows" value={sort} onChange={(e) => setSort(e.target.value as Sort)}>
          <option value="updated">Last changed</option>
          <option value="name">Name</option>
        </select>
        <span className="spacer" />
        {workflows.data && <span className="muted small" data-testid="workflow-count">
          {filtered ? `${view.total} of ${workflows.data.items.length}` : view.total} workflow{(filtered ? workflows.data.items.length : view.total) === 1 ? "" : "s"}</span>}
      </div>
      <QueryStatus q={workflows} what="workflows" />
      {workflows.data?.items.length === 0 && (
        <EmptyState icon={LayoutGrid} title="No workflows yet">Start from a template below, or with an empty canvas.</EmptyState>
      )}
      {workflows.data && workflows.data.items.length > 0 && view.total === 0 && (
        <div className="empty-state">No workflow matches{q.trim() ? ` “${q.trim()}”` : ""}{changed !== "any" ? ` changed ${CHANGED.find((c) => c.id === changed)!.label.toLowerCase()}` : ""}.</div>
      )}
      {act.error && <p className="error-text small" role="alert">{(act.error as Error).message}</p>}
      {view.total > 0 && <Table className="wf-table" bodyTestId="workflow-list" columns={[
        { label: "Name" }, { label: "Status" }, { label: "Last run", className: "wf-run" }, { label: "Triggers", className: "wf-triggers" },
        { label: "Last changed", className: "wf-changed" }, { label: "Actions", hidden: true },
      ]}>
        {view.rows.map((w) => {
          const st = status.get(w.id);
          const pub = publishState(st);
          const run = st?.last_run;
          return (
          <tr key={w.id}>
            <td className="wf-name"><Link to={`/workflows/${w.id}`}>{w.name}</Link></td>
            <td className="wf-status" data-testid={`wf-status-${w.name}`}>{live.data && <Badge tone={pub.tone} title={pub.title}>{pub.label}</Badge>}</td>
            <td className="wf-run small">{run
              ? <span title={`${exact(run.started_at)}${run.error ? ` — ${run.error}` : ""}`}>
                  <Badge tone={runState(run.status).tone}>{runState(run.status).label}</Badge> <span className="muted">{ago(run.started_at)}</span>
                </span>
              : live.data && <span className="muted">Never run</span>}</td>
            <td className="wf-triggers">{triggerBadges(st?.triggers).map((b) => (
              <Badge key={b.kind} tone={b.on ? "running" : "neutral"} title={b.title}>{b.label}{b.on ? "" : " (off)"}</Badge>
            ))}</td>
            <td className="wf-changed muted small" title={`${exact(w.updated_at)} · draft v${w.version}`}>{ago(w.updated_at)}</td>
            <td className="wf-actions">{canBuild && (
              <Menu testId={`workflow-menu-${w.name}`} title={`More for ${w.name}`} className="row-menu"
                label={<MoreHorizontal size={16} aria-label={`more for ${w.name}`} />}>
                {(close) => (
                  <>
                    <button type="button" role="menuitem" onClick={async () => {
                      close();
                      const name = (await promptDialog({ title: "Rename the workflow", confirm: "Rename", input: { label: "Name", value: w.name, required: true } }))?.trim();
                      if (name && name !== w.name) act.mutate({ kind: "rename", id: w.id, name });
                    }}>Rename…</button>
                    <button type="button" role="menuitem" onClick={() => { close(); act.mutate({ kind: "duplicate", id: w.id }); }}>Duplicate</button>
                    <hr />
                    <button type="button" role="menuitem" className="danger-item" onClick={async () => {
                      close();
                      if (await confirmDialog({
                        title: `Delete ${w.name}?`,
                        body: "Its versions, runs, published endpoints, datasets and evaluations are deleted too. This cannot be undone.",
                        confirm: "Delete", danger: true,
                      })) act.mutate({ kind: "delete", id: w.id, name: w.name });
                    }}>Delete…</button>
                  </>
                )}
              </Menu>
            )}</td>
          </tr>
          );
        })}
      </Table>}
      {view.pages > 1 && (
        <nav className="pager" aria-label="workflow pages">
          <span className="muted small">{view.from}–{view.to} of {view.total}</span>
          <span className="spacer" />
          <button type="button" className="small" aria-label="previous page" disabled={view.page === 1}
            onClick={() => setPage(view.page - 1)}><ChevronLeft size={14} /></button>
          {pageNumbers(view.page, view.pages).map((n, i) => n === "…"
            ? <span key={`gap${i}`} className="muted small">…</span>
            : <button type="button" key={n} className={`small${n === view.page ? " active" : ""}`} aria-current={n === view.page ? "page" : undefined}
                aria-label={`page ${n}`} onClick={() => setPage(n)}>{n}</button>)}
          <button type="button" className="small" aria-label="next page" disabled={view.page === view.pages}
            onClick={() => setPage(view.page + 1)}><ChevronRight size={14} /></button>
        </nav>
      )}
    </section>
  );
}
