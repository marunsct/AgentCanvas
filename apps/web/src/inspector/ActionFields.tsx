/** Settings of the steps that act (HELP-1a), for people who do not write JSON or templates: the connection a step sends
 * from, picked from the project's (Settings › Mailboxes and webhooks), and fields to send as rows of a name and a value, where a
 * value is text or a data field of the flow. */
import type { FieldProps, WidgetProps } from "@rjsf/utils";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useId, useState } from "react";
import { Link } from "react-router";
import { useShallow } from "zustand/react/shallow";
import { apiFetch } from "../api/client";
import type { ActionConnectionOut } from "../api/generated";
import { PROJECT_ID } from "../api/queries";
import { useEditor } from "../editor/store";
import { useTables } from "../tables/tables";

export const ACTION_CONNECTIONS = ["action-connections", PROJECT_ID] as const;

export function useActionConnections() {
  return useQuery({
    queryKey: ACTION_CONNECTIONS,
    queryFn: () => apiFetch<ActionConnectionOut[]>(`/projects/${PROJECT_ID}/action-connections`),
  });
}

/** What a step of this type sends without a connection, in plain words ("" when it needs none). */
const WITHOUT: Record<string, string> = {
  "action.email": "— the server's mail server —",
  "action.http": "— no sign-in —",
  "action.message": "— choose where to post —",
  "action.add_row": "— the table above —",
};

/** A step's connection: one of the project's that this kind of step can use (a name none has stays, marked). */
export function ActionConnectionWidget(props: WidgetProps) {
  const { id, value, onChange, disabled, readonly, formContext } = props;
  const stepType = (formContext as { nodeType?: string } | undefined)?.nodeType ?? "";
  const list = useActionConnections();
  const usable = (list.data ?? []).filter((c) => !stepType || c.steps.includes(stepType));
  const name = typeof value === "string" ? value : "";
  const chosen = usable.find((c) => c.name === name);
  const known = !name || !list.data || Boolean(chosen);
  return (
    <>
      <select id={id} value={name} disabled={disabled || readonly} className={known ? "" : "invalid"}
        onChange={(e) => onChange(e.target.value || undefined)}>
        <option value="">{WITHOUT[stepType] ?? "— none —"}</option>
        {!known && <option value={name}>{name} (not a connection this step can use)</option>}
        {usable.map((c) => (
          <option key={c.id} value={c.name}>{c.name} ({c.kind_label}{c.status === "failed" ? ", last test failed" : ""})</option>
        ))}
      </select>
      {chosen?.needs && <p className="small error-text">{chosen.needs}</p>}
      {list.data && usable.length === 0 && (
        <p className="small muted">No connections yet: add one in <Link to="/settings/action-connections">Settings › Mailboxes and webhooks</Link>.</p>
      )}
    </>
  );
}

/** A step's table: one of the project's, or, for an Add row step, a new name (made with the step's first row). */
export function DataTableWidget(props: WidgetProps) {
  const { id, value, onChange, disabled, readonly, formContext } = props;
  const reads = (formContext as { nodeType?: string } | undefined)?.nodeType === "action.read_rows";
  const list = useTables();
  const name = typeof value === "string" ? value : "";
  const known = !name || !list.data || list.data.some((t) => t.name === name);
  const listId = `${id}-tables`;
  return (
    <>
      <input id={id} list={listId} value={name} disabled={disabled || readonly} placeholder="Leads"
        onChange={(e) => onChange(e.target.value || undefined)} />
      <datalist id={listId}>
        {(list.data ?? []).map((t) => <option key={t.id} value={t.name}>{`${t.rows} rows`}</option>)}
      </datalist>
      {!known && (reads ? <p className="small warn-text">This project has no table by that name yet: pick one from the list.</p>
        : <p className="small muted">A new table: the first row a live run adds makes it.</p>)}
      <p className="small muted">See the rows in <Link to="/tables">Tables</Link>.</p>
    </>
  );
}

type Row = { name: string; value: string };

const WHOLE = /^\{\{\s*state\.([A-Za-z_][A-Za-z0-9_]*)\s*\}\}$/;

/** `{"a": "x"}` as rows, in order. */
export function toRows(data: unknown): Row[] {
  if (!data || typeof data !== "object" || Array.isArray(data)) return [];
  return Object.entries(data as Record<string, unknown>).map(([name, value]) => ({ name, value: typeof value === "string" ? value : JSON.stringify(value) }));
}

/** Rows back as an object: a row with no name is left out until it has one; the last of two same names wins. */
export function fromRows(rows: Row[]): Record<string, string> | undefined {
  const out: Record<string, string> = {};
  for (const r of rows) if (r.name.trim()) out[r.name.trim()] = r.value;
  return Object.keys(out).length ? out : undefined;
}

/** Fields to send (or address parameters, or headers): rows of a name and a value. A value is text that may name data
 * fields, or one whole data field picked from the list (a list or a number is then sent as it is). */
export function KeyValuesField(props: FieldProps) {
  const { formData, onChange, fieldPathId, disabled, readonly, schema } = props;
  const channels = useEditor(useShallow((s) => s.wf?.state.channels.map((c) => c.name) ?? NONE));
  // the rows as typed (one being named has no name yet), following changes made elsewhere (undo, Copilot)
  const [rows, setRows] = useState<Row[]>(() => toRows(formData));
  const outside = JSON.stringify(formData ?? null);
  useEffect(() => {
    setRows((now) => (JSON.stringify(fromRows(now) ?? null) === outside ? now : toRows(JSON.parse(outside))));
  }, [outside]);
  const base = useId();
  const off = disabled || readonly;
  // names that are data fields (Set values: what it fills): pick one, or type a new one
  const fieldNames = Boolean((schema as { propertyNames?: unknown }).propertyNames);
  const set = (next: Row[]) => { setRows(next); onChange(fromRows(next), fieldPathId.path); };
  const change = (i: number, part: Partial<Row>) => set(rows.map((r, j) => (j === i ? { ...r, ...part } : r)));
  return (
    <fieldset className="schema-field key-values" aria-label={String(schema.title ?? "fields")}>
      <legend>{schema.title}</legend>
      {rows.length > 0 && (
        <table className="table compact">
          <thead><tr><th>{fieldNames ? "Data field" : "Name"}</th><th>Value</th><th aria-label="remove" /></tr></thead>
          <tbody>
            {rows.map((r, i) => {
              const whole = WHOLE.exec(r.value)?.[1];
              return (
                <tr key={i}>
                  <td><input aria-label={`name ${i + 1}`} className="mono" value={r.name} disabled={off}
                    list={fieldNames ? `${base}-fields` : undefined} placeholder={fieldNames ? "data field" : undefined}
                    onChange={(e) => change(i, { name: e.target.value })} /></td>
                  <td>
                    <div className="row gap">
                      <input aria-label={`value ${i + 1}`} value={r.value} disabled={off} placeholder="text, or pick a data field"
                        onChange={(e) => change(i, { value: e.target.value })} />
                      <select aria-label={`data field for ${r.name || `row ${i + 1}`}`} value={whole ?? ""} disabled={off}
                        onChange={(e) => change(i, { value: e.target.value ? `{{ state.${e.target.value} }}` : "" })}>
                        <option value="">text</option>
                        {channels.map((c) => <option key={c} value={c}>{c}</option>)}
                      </select>
                    </div>
                  </td>
                  <td><button type="button" className="link small" disabled={off} aria-label={`remove ${r.name || `row ${i + 1}`}`}
                    onClick={() => set(rows.filter((_, j) => j !== i))}>Remove</button></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
      {fieldNames && <datalist id={`${base}-fields`}>{channels.map((c) => <option key={c} value={c} />)}</datalist>}
      {!off && (
        <button type="button" className="small" id={`${base}-add`}
          onClick={() => set([...rows, { name: "", value: "" }])}>
          {fieldNames ? "Add a data field" : "Add a field"}
        </button>
      )}
      {schema.description && <p className="small muted">{schema.description}</p>}
    </fieldset>
  );
}

const NONE: string[] = [];
