/** Home's list of the project's workflows: a compact table, 25 at a time, found by name, filtered by when it
 * changed, sorted; per workflow whether it is live, its last run and its triggers; open, rename, duplicate or delete. */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, LayoutGrid, MoreHorizontal } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { apiFetch } from "../api/client";
import { useWorkflows } from "../api/queries";
import { useCan } from "../api/session";
import { t as tr, useT } from "../i18n";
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
  const t = useT();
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
      if (kind === "rename") toast(tr("workflows.renamed", { name: name ?? "" }));
      if (kind === "delete") toast(tr("workflows.deleted", { name: name ?? "" }));
      if (kind === "duplicate") { toast(tr("workflows.duplicated")); navigate(`/workflows/${(out as { id: string }).id}`); }
    },
  });
  const view = useMemo(() => listPage(workflows.data?.items ?? [], { q, changed, sort, page }), [workflows.data, q, changed, sort, page]);
  const filtered = q.trim() !== "" || changed !== "any";
  const total = workflows.data?.items.length ?? 0;
  const noMatch = () => {
    const when = t(CHANGED.find((c) => c.id === changed)!.label);
    if (changed === "any") return q.trim() ? t("workflows.noMatchText", { q: q.trim() }) : t("workflows.noMatch");
    return q.trim() ? t("workflows.noMatchBoth", { q: q.trim(), when }) : t("workflows.noMatchChanged", { when });
  };

  return (
    <section aria-label={t("workflows.label")}>
      <div className="row gap list-tools">
        <input type="search" placeholder={t("workflows.search")} aria-label={t("workflows.searchLabel")} value={q}
          onChange={(e) => { setQ(e.target.value); setPage(1); }} />
        <select aria-label={t("workflows.changedLabel")} value={changed} onChange={(e) => { setChanged(e.target.value as Changed); setPage(1); }}>
          {CHANGED.map((c) => <option key={c.id} value={c.id}>{t(c.label)}</option>)}
        </select>
        <select aria-label={t("workflows.sortLabel")} value={sort} onChange={(e) => setSort(e.target.value as Sort)}>
          <option value="updated">{t("workflows.lastChanged")}</option>
          <option value="name">{t("common.name")}</option>
        </select>
        <span className="spacer" />
        {workflows.data && <span className="muted small" data-testid="workflow-count">
          {filtered ? t("workflows.countOf", { found: view.total, n: total }) : t("workflows.count", { n: view.total })}</span>}
      </div>
      <QueryStatus q={workflows} what={t("workflows.what")} />
      {workflows.data?.items.length === 0 && (
        <EmptyState icon={LayoutGrid} title={t("workflows.none")}>{t("workflows.noneBody")}</EmptyState>
      )}
      {workflows.data && workflows.data.items.length > 0 && view.total === 0 && (
        <div className="empty-state">{noMatch()}</div>
      )}
      {act.error && <p className="error-text small" role="alert">{(act.error as Error).message}</p>}
      {view.total > 0 && <Table className="wf-table" bodyTestId="workflow-list" columns={[
        { label: t("common.name") }, { label: t("workflows.status") }, { label: t("workflows.lastRun"), className: "wf-run" },
        { label: t("workflows.triggers"), className: "wf-triggers" }, { label: t("workflows.lastChanged"), className: "wf-changed" },
        { label: t("workflows.actions"), hidden: true },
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
              : live.data && <span className="muted">{t("workflows.neverRun")}</span>}</td>
            <td className="wf-triggers">{triggerBadges(st?.triggers).map((b) => (
              <Badge key={b.kind} tone={b.on ? "running" : "neutral"} title={b.title}>{b.on ? b.label : t("workflows.off", { label: b.label })}</Badge>
            ))}</td>
            <td className="wf-changed muted small" title={t("workflows.draftVersion", { when: exact(w.updated_at), version: String(w.version) })}>{ago(w.updated_at)}</td>
            <td className="wf-actions">{canBuild && (
              <Menu testId={`workflow-menu-${w.name}`} title={t("workflows.more", { name: w.name })} className="row-menu"
                label={<MoreHorizontal size={16} aria-label={t("workflows.moreLabel", { name: w.name })} />}>
                {(close) => (
                  <>
                    <button type="button" role="menuitem" onClick={async () => {
                      close();
                      const name = (await promptDialog({ title: t("workflows.renameTitle"), confirm: t("workflows.rename"), input: { label: t("common.name"), value: w.name, required: true } }))?.trim();
                      if (name && name !== w.name) act.mutate({ kind: "rename", id: w.id, name });
                    }}>{t("workflows.renameMenu")}</button>
                    <button type="button" role="menuitem" onClick={() => { close(); act.mutate({ kind: "duplicate", id: w.id }); }}>{t("workflows.duplicate")}</button>
                    <hr />
                    <button type="button" role="menuitem" className="danger-item" onClick={async () => {
                      close();
                      if (await confirmDialog({
                        title: t("workflows.deleteTitle", { name: w.name }),
                        body: t("workflows.deleteBody"),
                        confirm: t("workflows.delete"), danger: true,
                      })) act.mutate({ kind: "delete", id: w.id, name: w.name });
                    }}>{t("workflows.deleteMenu")}</button>
                  </>
                )}
              </Menu>
            )}</td>
          </tr>
          );
        })}
      </Table>}
      {view.pages > 1 && (
        <nav className="pager" aria-label={t("workflows.pages")}>
          <span className="muted small">{t("workflows.range", { from: view.from, to: view.to, total: view.total })}</span>
          <span className="spacer" />
          <button type="button" className="small" aria-label={t("workflows.previousPage")} disabled={view.page === 1}
            onClick={() => setPage(view.page - 1)}><ChevronLeft size={14} /></button>
          {pageNumbers(view.page, view.pages).map((n, i) => n === "…"
            ? <span key={`gap${i}`} className="muted small">…</span>
            : <button type="button" key={n} className={`small${n === view.page ? " active" : ""}`} aria-current={n === view.page ? "page" : undefined}
                aria-label={t("workflows.page", { n })} onClick={() => setPage(n)}>{n}</button>)}
          <button type="button" className="small" aria-label={t("workflows.nextPage")} disabled={view.page === view.pages}
            onClick={() => setPage(view.page + 1)}><ChevronRight size={14} /></button>
        </nav>
      )}
    </section>
  );
}
