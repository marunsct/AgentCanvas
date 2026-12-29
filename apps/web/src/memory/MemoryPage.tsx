/** Memory inspector (M4-T12, FR-MEM-04): browse namespaces, search and delete memories, erase a namespace. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { apiFetch } from "../api/client";
import { QueryStatus } from "../ui/QueryStatus";
import type { NamespaceOut as Namespace, MemoryItem } from "../api/generated";
import { confirmDialog } from "../ui/dialog";
import { PageHeader } from "../ui/PageHeader";
import { useWorkflows } from "../api/queries";
import { useCan, useCanOrg } from "../api/session";
import { ago, exact } from "../ui/time";
import { EmptyState } from "../ui/EmptyState";
import { useDebounced } from "../ui/useDebounced";
import { Brain } from "lucide-react";
import { latestError } from "../settings/latest";



const qs = (params: Record<string, string>) => new URLSearchParams(params).toString();
export const SEARCH_DELAY_MS = 300;

export function MemoryPage() {
  const qc = useQueryClient();
  const canBuild = useCan("builder");
  const seesAll = useCanOrg("admin"); // the server lists everyone's memories to administrators only
  const [open, setOpen] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const spaces = useQuery({ queryKey: ["memory", "namespaces"], queryFn: () => apiFetch<Namespace[]>("/memory/namespaces") });
  const current = selected ?? spaces.data?.[0]?.namespace ?? null;
  // a workflow's memories are kept under its id: show its name (one of another project keeps the id)
  const workflows = useWorkflows(Boolean(spaces.data?.some((s) => s.parts?.[1] === "workflow")));
  const named = (s: string) => s.split("/").map((p, i) => (i === 2 && workflows.data?.items.find((w) => w.id === p)?.name) || p).join("/");
  const q = useDebounced(search.trim(), SEARCH_DELAY_MS); // one search when the typing pauses, not one per key
  const items = useQuery({
    queryKey: ["memory", "items", current, q],
    queryFn: () => apiFetch<MemoryItem[]>(`/memory/items?${qs({ namespace: current!, ...(q ? { q } : {}) })}`),
    enabled: Boolean(current),
  });
  const refresh = () => void qc.invalidateQueries({ queryKey: ["memory"] });
  const remove = useMutation({
    mutationFn: (key: string) => apiFetch(`/memory/items?${qs({ namespace: current!, key })}`, { method: "DELETE" }),
    onSuccess: refresh,
  });
  const erase = useMutation({
    mutationFn: (namespace: string) => apiFetch(`/memory/namespaces?${qs({ namespace })}`, { method: "DELETE" }),
    onSuccess: () => { setSelected(null); refresh(); },
  });

  return (
    <div className="page">
      <PageHeader title="Memory" description={<>What agents and memory nodes remember across conversations, per space and owner.</>} />
      <QueryStatus q={spaces} what="memory spaces" />
      {spaces.data?.length === 0 && (
        <EmptyState icon={Brain} title={seesAll ? "Nothing has been remembered yet" : "Nothing is remembered about you"} testId="memory-empty">
          {!seesAll && <>You see your own memories; those of other people and of whole workflows are shown to administrators.{" "}</>}
          Agents with long-term memory, and Remember blocks, store what they learn here, per space and person.
          Documents for workflows to search go in <Link to="/knowledge">Knowledge</Link>.
        </EmptyState>
      )}
      <div className="memory-layout">
        <nav aria-label="memory namespaces">
          {spaces.data?.map((s) => (
            <button type="button" key={s.namespace} className={s.namespace === current ? "active" : ""} title={s.namespace}
              onClick={() => setSelected(s.namespace)}>{named(s.namespace)}</button>
          ))}
        </nav>
        {current && (
          <section aria-label="memories">
            <div className="row gap">
              <input placeholder="Search memories…" value={search} onChange={(e) => setSearch(e.target.value)} aria-label="search memories" />
              {canBuild && <button type="button" className="danger" disabled={erase.isPending}
                onClick={async () => { if (await confirmDialog({ title: `Erase every memory under ${named(current)}?`, body: "This cannot be undone.", confirm: "Erase all", danger: true })) erase.mutate(current); }}>
                Erase all
              </button>}
            </div>
            <QueryStatus q={items} what="memories" />
            {latestError(remove, erase) && <p className="error-text small" role="alert">Could not delete: {latestError(remove, erase)!.message}</p>}
            <table className="memory-table">
              <thead><tr><th>Key</th><th>Value</th><th>Updated</th><th /></tr></thead>
              <tbody>
                {items.data?.map((i) => (
                  <tr key={i.key} data-testid="memory-item">
                    <td><code>{i.key}</code></td>
                    <td>{(() => {
                      const text = JSON.stringify(i.value, null, 2);
                      const long = text.length > 600;
                      return <>
                        <pre className="json">{long && open !== i.key ? `${text.slice(0, 600)}…` : text}</pre>
                        {long && <button type="button" className="link small" onClick={() => setOpen(open === i.key ? null : i.key)}>{open === i.key ? "Show less" : "Show all"}</button>}
                      </>;
                    })()}</td>
                    <td className="muted small" title={i.updated_at ? exact(i.updated_at) : undefined}>{i.updated_at ? ago(i.updated_at) : ""}</td>
                    <td>{canBuild && <button type="button" aria-label={`delete ${i.key}`} onClick={async () => {
                      if (await confirmDialog({ title: `Delete the memory ${i.key}?`, body: "Agents will no longer recall it.", confirm: "Delete", danger: true })) remove.mutate(i.key);
                    }}>Delete</button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {items.data?.length === 0 && <p className="muted">No memories match.</p>}
          </section>
        )}
      </div>
    </div>
  );
}
