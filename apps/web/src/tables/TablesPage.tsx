/** The project's tables (HELP-1b): what Add row steps wrote, like a simple spreadsheet. Everyone sees the rows and
 * downloads a table as CSV (for Excel or Google Sheets); builders make, rename, empty and delete tables and remove
 * rows. A step that names a table the project does not have yet makes it with its first row. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Table2 } from "lucide-react";
import { useState } from "react";
import { apiDownload, apiFetch } from "../api/client";
import type { RowsOut, TableOut } from "../api/generated";
import { PROJECT_ID } from "../api/queries";
import { useCan } from "../api/session";
import { confirmDialog, promptDialog, toast } from "../ui/dialog";
import { EmptyState } from "../ui/EmptyState";
import { PageHeader } from "../ui/PageHeader";
import { QueryStatus } from "../ui/QueryStatus";
import { ago, exact } from "../ui/time";
import { TABLES, useTables } from "./tables";
import { latestError } from "../settings/latest";

export const PAGE = 100;
export const MOST = 500; // rows shown at most: the CSV has them all

/** "Name, Email, Score" (or one a line) as columns: trimmed, empty ones and repeats left out. */
export function parseColumns(text: string): string[] {
  const out: string[] = [];
  for (const c of text.split(/[,\n]/).map((s) => s.trim())) if (c && !out.includes(c)) out.push(c);
  return out;
}

export function TablesPage() {
  const qc = useQueryClient();
  const canBuild = useCan("builder");
  const base = `/projects/${PROJECT_ID}/tables`;
  const list = useTables();
  const [selected, setSelected] = useState<string | null>(null);
  const [pages, setPages] = useState(1);
  const current = list.data?.find((t) => t.id === selected) ?? list.data?.[0] ?? null;
  const rows = useQuery({
    queryKey: [...TABLES, "rows", current?.id, pages],
    queryFn: () => apiFetch<RowsOut>(`${base}/${current!.id}/rows?limit=${Math.min(PAGE * pages, MOST)}`),
    enabled: Boolean(current),
  });
  const refresh = () => void qc.invalidateQueries({ queryKey: TABLES });
  const create = useMutation({
    mutationFn: (body: { name: string; columns: string[] }) => apiFetch<TableOut>(base, { method: "POST", json: body }),
    onSuccess: (t) => { toast(`Made the table ${t.name}`); setSelected(t.id); refresh(); },
  });
  const rename = useMutation({
    mutationFn: ({ t, name }: { t: TableOut; name: string }) => apiFetch<TableOut>(`${base}/${t.id}`, { method: "PATCH", json: { name } }),
    onSuccess: (t) => { toast(`Renamed to ${t.name}`); refresh(); },
  });
  const empty = useMutation({
    mutationFn: (t: TableOut) => apiFetch(`${base}/${t.id}/rows`, { method: "DELETE" }),
    onSuccess: (_, t) => { toast(`Emptied ${t.name}`); refresh(); },
  });
  const remove = useMutation({
    mutationFn: (t: TableOut) => apiFetch(`${base}/${t.id}`, { method: "DELETE" }),
    onSuccess: (_, t) => { // only the list is read again: the deleted table's rows are gone (a 404)
      toast(`Deleted ${t.name}`);
      qc.setQueryData<TableOut[]>(TABLES, (old) => old?.filter((o) => o.id !== t.id));
      setSelected(null);
      void qc.invalidateQueries({ queryKey: TABLES, exact: true });
    },
  });
  const removeRow = useMutation({
    mutationFn: ({ table, id }: { table: string; id: string }) => apiFetch(`${base}/${table}/rows/${id}`, { method: "DELETE" }),
    onSuccess: refresh,
  });
  const download = useMutation({ mutationFn: (t: TableOut) => apiDownload(`${base}/${t.id}/csv`, `${t.name}.csv`) });
  const failed = latestError(create, rename, empty, remove, removeRow, download);

  const newTable = async () => {
    const name = await promptDialog({ title: "New table", body: "Add row steps can then add rows to it.", confirm: "Next",
      input: { label: "Name", placeholder: "Leads", required: true } });
    if (!name) return;
    const columns = await promptDialog({ title: `Columns of ${name}`, body: "Separated by commas. Steps can add more later.",
      confirm: "Make the table", input: { label: "Columns", placeholder: "Name, Email, Score" } });
    if (columns === null) return;
    create.mutate({ name: name.trim(), columns: parseColumns(columns) });
  };
  const columns = rows.data?.columns ?? current?.columns ?? [];
  // a column a row has but the table no longer shows is still shown (nothing a step wrote is hidden)
  const extra = [...new Set((rows.data?.rows ?? []).flatMap((r) => Object.keys(r.values)))].filter((c) => !columns.includes(c));
  const shown = [...columns, ...extra];

  return (
    <div className="page">
      <PageHeader title="Tables" description={<>Rows that Add row steps wrote, kept in this project. Download a table as CSV to open it in Excel or Google Sheets.</>}
        actions={canBuild ? <button type="button" className="primary" onClick={newTable}>New table</button> : undefined} />
      <QueryStatus q={list} what="the project's tables" />
      {failed && <p className="error-text small" role="alert">{(failed as Error).message}</p>}
      {list.data?.length === 0 && (
        <EmptyState icon={Table2} title="No tables yet" testId="tables-empty">
          Add an <strong>Add row</strong> step to a workflow and name a table: it is made with the first row. Or make one here.
        </EmptyState>
      )}
      {current && (
        <div className="memory-layout">
          <nav aria-label="tables">
            {list.data?.map((t) => (
              <button type="button" key={t.id} className={t.id === current.id ? "active" : ""}
                onClick={() => { setSelected(t.id); setPages(1); }}>
                {t.name} <span className="muted small">· {t.rows}</span>
              </button>
            ))}
          </nav>
          <section aria-label={`table ${current.name}`}>
            <div className="row gap wrap">
              <strong>{current.name}</strong>
              <span className="muted small">{current.rows} {current.rows === 1 ? "row" : "rows"} · changed {ago(current.updated_at)}</span>
              <span className="spacer" />
              <button type="button" disabled={download.isPending} onClick={() => download.mutate(current)}>Download CSV</button>
              {canBuild && <>
                <button type="button" onClick={async () => {
                  const name = await promptDialog({ title: `Rename ${current.name}`, body: "Steps that name the old name will make a new table.",
                    confirm: "Rename", input: { label: "Name", value: current.name, required: true } });
                  if (name && name.trim() !== current.name) rename.mutate({ t: current, name: name.trim() });
                }}>Rename</button>
                <button type="button" disabled={!current.rows || empty.isPending} onClick={async () => {
                  if (await confirmDialog({ title: `Remove every row of ${current.name}?`, body: "The table and its columns stay. This cannot be undone.", confirm: "Empty", danger: true })) empty.mutate(current);
                }}>Empty</button>
                <button type="button" className="danger" disabled={remove.isPending} onClick={async () => {
                  if (await confirmDialog({ title: `Delete the table ${current.name}?`, body: "Its rows are deleted too. This cannot be undone.", confirm: "Delete", danger: true })) remove.mutate(current);
                }}>Delete</button>
              </>}
            </div>
            <QueryStatus q={rows} what="the table's rows" />
            {rows.data && rows.data.rows.length === 0 && <p className="muted">No rows yet. A live run of an Add row step adds one; dry runs and saved tests only preview.</p>}
            {rows.data && rows.data.rows.length > 0 && (
              <div className="table-scroll">
                <table className="memory-table" data-testid="table-rows">
                  <thead><tr>{shown.map((c) => <th key={c}>{c}</th>)}<th>Added</th>{canBuild && <th aria-label="remove" />}</tr></thead>
                  <tbody>
                    {rows.data.rows.map((r) => (
                      <tr key={r.id}>
                        {shown.map((c) => <td key={c}>{r.values[c] ?? ""}</td>)}
                        <td className="muted small" title={`${exact(r.created_at)}${r.step ? ` · by ${r.step}` : ""}${r.run_id ? ` · run ${r.run_id}` : ""}`}>{ago(r.created_at)}</td>
                        {canBuild && <td><button type="button" className="link small" aria-label={`remove row ${r.id}`} disabled={removeRow.isPending}
                          onClick={async () => {
                            const values = shown.map((c) => r.values[c]).filter(Boolean).join(", ");
                            if (await confirmDialog({ title: `Remove this row of ${current.name}?`, body: `${values.length > 200 ? `${values.slice(0, 200)}…` : values || "An empty row"}. This cannot be undone.`,
                              confirm: "Remove", danger: true })) removeRow.mutate({ table: current.id, id: r.id });
                          }}>Remove</button></td>}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {rows.data && rows.data.rows.length < rows.data.total && (rows.data.rows.length < MOST ? (
              <button type="button" className="small" onClick={() => setPages(pages + 1)}>
                Show older rows ({rows.data.total - rows.data.rows.length} more)
              </button>
            ) : <p className="muted small">The newest {MOST} rows are shown: download the CSV for all {rows.data.total}.</p>)}
          </section>
        </div>
      )}
    </div>
  );
}
