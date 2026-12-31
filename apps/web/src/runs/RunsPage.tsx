/** Runs: the project's conversations (threads), newest first, with status, where they came from, duration and cost;
 * open one in the editor's timeline, or delete it. */
import { useInfiniteQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { apiFetch } from "../api/client";
import type { ThreadOut, ThreadPage } from "../api/generated";
import { PROJECT_ID, useWorkflows } from "../api/queries";
import { useCan } from "../api/session";
import { confirmDialog, toast } from "../ui/dialog";
import { PageHeader } from "../ui/PageHeader";
import { QueryStatus } from "../ui/QueryStatus";
import { ago, exact } from "../ui/time";
import { Badge, type Tone } from "../ui/Badge";
import { EmptyState } from "../ui/EmptyState";
import { Table } from "../ui/Table";
import { AddToDataset } from "./AddToDataset";
import { outcome, sinceFor, sourceLabel, WHEN, type When } from "./runs";
import { Activity } from "lucide-react";
import { Fragment } from "react";
import { TrajectoryView } from "../run/TrajectoryView";
import { ErrorFix } from "../run/RunError";
import { RunSearch } from "./RunSearch";
import { RunAsk } from "./RunAsk";
import { RunDigest } from "./RunDigest";

const STATUS: Record<string, { label: string; tone: Tone }> = {
  done: { label: "done", tone: "ok" },
  running: { label: "running", tone: "running" },
  interrupted: { label: "waiting for a person", tone: "warn" },
  error: { label: "failed", tone: "err" },
  stopped: { label: "stopped", tone: "neutral" },
};

export function duration(t: Pick<ThreadOut, "last_started_at" | "last_ended_at">): string {
  if (!t.last_started_at || !t.last_ended_at) return "";
  const ms = new Date(t.last_ended_at).getTime() - new Date(t.last_started_at).getTime();
  if (!(ms >= 0)) return "";
  return ms < 1000 ? `${ms} ms` : ms < 60_000 ? `${(ms / 1000).toFixed(1)} s` : `${Math.round(ms / 60_000)} min`;
}

/** While a conversation in the list is running (or waiting for a run slot), the list is read again every few seconds so
 * it shows how it ended; with none, not at all (Refresh reads it on demand). */
export const POLL_MS = 4000;
export function refreshEvery(pages: (ThreadPage | undefined)[] | undefined): number | false {
  const live = (pages ?? []).some((p) => Array.isArray(p?.items) && p.items.some((t) => t.status === "running"));
  return live ? POLL_MS : false;
}

export function RunsPage() {
  // the filters are in the address: a reload, or Back from a run opened here, keeps them, and a link carries them
  const [params, setParams] = useSearchParams();
  const status = Object.keys(STATUS).find((k) => k === params.get("status")) ?? "";
  const workflow = params.get("workflow") ?? "";
  const when = (WHEN.find((w) => w.id === params.get("when"))?.id ?? "") as When;
  const filter = (name: "status" | "workflow" | "when", value: string) => {
    setParams((p) => {
      if (value) p.set(name, value);
      else p.delete(name);
      return p;
    }, { replace: true });
    setPicked([]);
  };
  const [opened, setOpened] = useState<string | null>(null); // the conversation whose trajectory shows
  const workflows = useWorkflows();
  const canBuild = useCan("builder");
  const qc = useQueryClient();
  const [picked, setPicked] = useState<string[]>([]); // conversations ticked to become dataset examples
  const threads = useInfiniteQuery({
    queryKey: ["threads", PROJECT_ID, status, workflow, when],
    initialPageParam: "",
    queryFn: ({ pageParam }) => {
      const q = new URLSearchParams({ project_id: PROJECT_ID, limit: "50" });
      if (status) q.set("status", status);
      if (workflow) q.set("workflow_id", workflow);
      const since = sinceFor(when);
      if (since) q.set("since", since);
      if (pageParam) q.set("cursor", pageParam);
      return apiFetch<ThreadPage>(`/threads?${q}`);
    },
    getNextPageParam: (last) => last?.next_cursor ?? undefined,
    refetchInterval: (q) => refreshEvery(q.state.data?.pages),
  });
  const remove = useMutation({
    mutationFn: (id: string) => apiFetch(`/threads/${id}`, { method: "DELETE" }),
    onSuccess: () => { toast("Deleted the conversation"); void qc.invalidateQueries({ queryKey: ["threads"] }); },
  });
  // a page of another shape (a server of another version) shows as nothing, not a crash
  const items = threads.data?.pages.flatMap((p) => (Array.isArray(p?.items) ? p.items : [])) ?? [];
  const chosen = items.filter((t) => picked.includes(t.id));
  const pick = (id: string, on: boolean) => setPicked((p) => (on ? [...p, id] : p.filter((x) => x !== id)));
  return (
    <div className="page runs-page">
      <PageHeader title="Runs" description="Every conversation with this project's workflows: from the editor, the API, triggers and share links." />
      <RunDigest />
      <RunAsk workflowId={workflow || undefined} />
      <RunSearch workflowId={workflow || undefined} />
      <div className="row gap wrap list-tools">
        <select aria-label="filter by status" value={status} onChange={(e) => filter("status", e.target.value)}>
          <option value="">Any status</option>
          {Object.entries(STATUS).map(([k, v]) => <option key={k} value={k}>{v.label}</option>)}
        </select>
        <select aria-label="filter by workflow" value={workflow} onChange={(e) => filter("workflow", e.target.value)}>
          <option value="">Every workflow</option>
          {workflows.data?.items.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
        </select>
        <select aria-label="filter by date" value={when} onChange={(e) => filter("when", e.target.value)}>
          {WHEN.map((w) => <option key={w.id} value={w.id}>{w.id ? `Started: ${w.label.toLowerCase()}` : "Started: any time"}</option>)}
        </select>
        <button type="button" className="small" onClick={() => void threads.refetch()} disabled={threads.isFetching}
          aria-label="refresh the runs">{threads.isFetching && !threads.isFetchingNextPage ? "Refreshing…" : "↻ Refresh"}</button>
      </div>
      {canBuild && chosen.length > 0 && <AddToDataset threads={chosen} onDone={() => setPicked([])} />}
      <QueryStatus q={threads} what="the runs" />
      {threads.data && items.length === 0 && (
        status || workflow || when
          ? <div className="empty-state">No runs match these filters.</div>
          : <EmptyState icon={Activity} title="No runs yet">Run a workflow from the editor with ▶ Test, or call a published one; every conversation shows here.</EmptyState>
      )}
      {items.length > 0 && (
        <Table className="runs-table" testId="runs" columns={[
          ...(canBuild ? [{ label: "Select", hidden: true }] : []),
          { label: "Status" }, { label: "Workflow" }, { label: "From" }, { label: "Started" }, { label: "Took" }, { label: "Runs" },
          { label: "Cost" }, { label: "Actions", hidden: true },
        ]}>
          {items.map((t) => {
            // a test that stopped at a question is over: nobody finds it in the Inbox
            const s = t.source === "test" && outcome(t) === "interrupted" ? { label: "ended at a question", tone: "neutral" as Tone }
              : STATUS[outcome(t)] ?? { label: t.status, tone: "neutral" as Tone };
            return (
              <Fragment key={t.id}>
              <tr>
                {canBuild && <td className="pick"><input type="checkbox" aria-label={`select conversation ${t.id}`} checked={picked.includes(t.id)}
                  onChange={(e) => pick(t.id, e.target.checked)} /></td>}
                <td data-label="Status"><Badge tone={s.tone}>{s.label}</Badge></td>
                <td data-label="Workflow"><div className="runs-what">
                  <Link to={`/workflows/${t.workflow_id}?thread=${t.id}`} title="Open in the editor's timeline">{t.workflow_name ?? t.workflow_id}</Link>
                  {t.title && <div className="muted small">{t.title}</div>}
                  {t.last_error && <div className="error-text small" title={t.last_error}>{t.last_error.length > 120 ? `${t.last_error.slice(0, 119)}…` : t.last_error}</div>}
                  <ErrorFix message={t.last_error} />
                </div></td>
                <td className="small" data-label="From">{sourceLabel(t)}</td>
                <td className="small" data-label="Started" title={t.last_started_at ? exact(t.last_started_at) : undefined}>{t.last_started_at ? ago(t.last_started_at) : "—"}</td>
                <td className="small" data-label="Took">{duration(t) || "—"}</td>
                <td className="small" data-label="Runs">{t.runs}</td>
                <td className="small" data-label="Cost">{t.cost_usd ? `$${t.cost_usd.toFixed(4)}` : "—"}</td>
                <td className="actions">
                  <button type="button" className="link small" aria-expanded={opened === t.id} aria-label={`trajectory of ${t.id}`}
                    onClick={() => setOpened(opened === t.id ? null : t.id)}>{opened === t.id ? "Hide steps" : "Trajectory"}</button>
                  {canBuild && (
                    <button type="button" className="link small" aria-label={`delete conversation ${t.id}`} disabled={remove.isPending}
                      onClick={async () => {
                        if (await confirmDialog({ title: "Delete this conversation?", body: "Its runs, checkpoints and pending decisions are deleted.", confirm: "Delete", danger: true })) remove.mutate(t.id);
                      }}>Delete</button>
                  )}
                </td>
              </tr>
              {opened === t.id && (
                <tr className="runs-trajectory"><td colSpan={canBuild ? 9 : 8}><TrajectoryView threadId={t.id} /></td></tr>
              )}
              </Fragment>
            );
          })}
        </Table>
      )}
      {remove.error && <p className="error-text small" role="alert">Could not delete: {(remove.error as Error).message}</p>}
      {threads.hasNextPage && (
        <button type="button" disabled={threads.isFetchingNextPage} onClick={() => void threads.fetchNextPage()}>
          {threads.isFetchingNextPage ? "Loading…" : "Load more"}
        </button>
      )}
    </div>
  );
}
