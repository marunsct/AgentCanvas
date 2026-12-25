/** Choosing what is inside an app instead of typing its id (FIX-10): the channels, folders, sheets, projects… a field
 * may have, read from the app with the connection the step will use. Used beside a field in a step, an app trigger
 * and a wizard. Typing the id, pasting the thing's web address, and data from an earlier step all stay possible: the
 * field itself belongs to whoever shows this. */
import { useInfiniteQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link } from "react-router";
import { apiFetch } from "../api/client";
import type { OptionOut, OptionsOut } from "../api/generated";
import { PROJECT_ID } from "../api/queries";
import { useCanOrg } from "../api/session";
import { msg, useT } from "../i18n";
import { useBusinessConnectors } from "./businessConnectors";

/** What the server says about a field that takes an id (`picking`): how it is chosen, or why it is typed. */
export interface Picking {
  title?: string; needs?: string[]; sets?: string[]; folders?: boolean; address?: string | null; typed?: string;
}
export type Pickings = Record<string, Picking>;
export type Values = Record<string, string>;

/** The id inside a pasted web address of the thing ("…/archives/C0123" → "C0123"), or the text as it is. Pure. */
export function fromAddress(text: string, picking: Picking | undefined): string {
  if (!picking?.address || !/^\s*https?:\/\//i.test(text)) return text;
  try {
    const found = new RegExp(picking.address).exec(text.trim())?.[1];
    return found ? decodeURIComponent(found) : text;
  } catch { return text; }
}

export interface PickerProps {
  connector: string;
  /** the action or trigger the field belongs to */
  owner: string;
  field: string;
  picking: Picking;
  /** the other fields as filled in so far */
  values: Values;
  identity?: string;
  /** the organisation's connection it names; none: the default one */
  connection?: string;
  disabled?: boolean;
  /** the chosen id, with the other fields it fills in and those chosen on the way (a team before its channel) */
  onPick: (patch: Values, option: OptionOut) => void;
}

const PROBLEMS = { off: msg("picker.off"), connect: msg("picker.connect"), refused: msg("picker.refused") };

/** What to do before the app is connected (P5): the list has to wait, the field does not. Said beside the closed list,
 * not after opening it. Nothing while the app can be asked, by the person's own connection or the organisation's. */
function NotConnected({ connector, picking, identity }: Pick<PickerProps, "connector" | "picking" | "identity">) {
  const t = useT();
  const app = useBusinessConnectors().data?.connectors.find((c) => c.id === connector);
  if (!app) return null;
  const mine = identity !== "service" && app.connection.you === "active";
  if (app.org.enabled && (mine || app.connection.service === "active")) return null;
  return (
    <p className="small muted" data-testid="picker-paste">
      {picking.address ? t("picker.pasteLink", { app: app.title }) : t("picker.typeId", { app: app.title })}</p>
  );
}

/** "Choose…" beside a field, opening the list. */
export function OptionPicker(props: PickerProps) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const [chosen, setChosen] = useState<{ id: string; label: string } | null>(null);
  const { picking, field, values, disabled } = props;
  if (picking.typed || !picking.title) return null;
  return (
    <div className="option-picker" data-testid={`picker-${field}`}>
      {chosen && chosen.id === values[field] && chosen.label !== chosen.id && <span className="small muted">{chosen.label} </span>}
      <button type="button" className="link small" aria-expanded={open} disabled={disabled} onClick={() => setOpen(!open)}>
        {open ? t("picker.close") : t("picker.choose", { what: picking.title })}
      </button>
      {!open && <NotConnected connector={props.connector} picking={picking} identity={props.identity} />}
      {open && (
        <OptionList {...props} onPick={(patch, o) => { setChosen({ id: o.id, label: o.label }); setOpen(false); props.onPick(patch, o); }} />
      )}
    </div>
  );
}

function OptionList({ connector, owner, field, picking, values, identity, connection, onPick }: PickerProps) {
  const t = useT();
  const admin = useCanOrg("admin");
  const [typed, setTyped] = useState("");
  const [search, setSearch] = useState("");
  const [path, setPath] = useState<{ id: string; label: string }[]>([]); // the folders opened, outermost first
  const [before, setBefore] = useState<Values>({}); // what it needs first and the action has no field for
  useEffect(() => {
    const wait = setTimeout(() => { setSearch(typed.trim()); if (typed.trim()) setPath([]); }, 350);
    return () => clearTimeout(wait);
  }, [typed]);
  const given = { ...values, ...before };
  // what an earlier step fills in stays: only a field left empty takes what was chosen on the way here
  const onTheWay = Object.fromEntries(Object.entries(before).filter(([k]) => !values[k]));
  const folder = path.at(-1)?.id;
  const list = useInfiniteQuery({
    queryKey: ["connector-options", connector, owner, field, identity ?? "starter", connection ?? "", search, folder ?? "", JSON.stringify(given)],
    initialPageParam: null as string | null,
    queryFn: ({ pageParam }) => apiFetch<OptionsOut>(`/connectors/${encodeURIComponent(connector)}/options/${encodeURIComponent(owner)}`, {
      method: "POST",
      json: { field, values: given, identity: identity ?? "starter", connection: connection || null, project_id: PROJECT_ID, search: search || null, folder: folder ?? null, cursor: pageParam },
    }),
    getNextPageParam: (last) => last.cursor ?? null,
    staleTime: 60_000, retry: false,
  });
  const first = list.data?.pages[0];
  const options = (list.data?.pages ?? []).flatMap((p) => p.options);
  if (first?.needs?.length) {
    const need = first.needs[0]; // one at a time: a project's workspace, then the project, then the task
    return (
      <div className="option-list" role="group" aria-label={picking.title}>
        <p className="small muted">{t("picker.first", { what: need.title })}</p>
        <OptionList connector={connector} owner={owner} field={need.field} picking={{ title: need.title }} values={given} identity={identity} connection={connection}
          onPick={(patch) => setBefore({ ...before, ...patch })} />
      </div>
    );
  }
  return (
    <div className="option-list" role="group" aria-label={picking.title}>
      <input type="search" value={typed} placeholder={t("picker.search")} aria-label={t("picker.searchFor", { what: picking.title ?? field })}
        onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); setSearch(typed.trim()); } }} onChange={(e) => setTyped(e.target.value)} />
      {path.length > 0 && (
        <p className="small">
          <button type="button" className="link small" onClick={() => setPath(path.slice(0, -1))}>{t("picker.up")}</button>{" "}
          {path.map((f) => f.label).join(" / ")}
        </p>
      )}
      {list.isLoading && <p className="small muted" role="status">{t("picker.loading")}</p>}
      {list.error && <p className="small error-text" role="alert">{t("picker.failed", { why: (list.error as Error).message })}</p>}
      {first?.problem && (
        <p className="small warn-text" role="note" data-testid="picker-problem">
          {t(PROBLEMS[first.problem.kind])}{" "}
          {first.problem.kind === "off" && !admin
            ? t("picker.askAdmin")
            : <Link to="/settings/connectors">{t("picker.settings")}</Link>}{" "}
          {picking.address ? t("picker.pasteInstead") : t("picker.typeInstead")}
        </p>
      )}
      <ul>
        {options.map((o) => (
          <li key={o.id} className="row gap">
            {o.pickable !== false
              ? (
                <button type="button" className="link" onClick={() => onPick({ ...onTheWay, ...o.sets, [field]: o.id }, o)}>
                  {o.label}{o.detail && o.detail !== o.label ? <small className="muted"> {o.detail}</small> : null}</button>
              )
              : <span>{o.label}</span>}
            {o.folder && (
              <button type="button" className="link small" aria-label={t("picker.openFolder", { name: o.label })}
                onClick={() => { setTyped(""); setSearch(""); setPath([...path, { id: o.id, label: o.label }]); }}>{t("picker.open")}</button>
            )}
          </li>
        ))}
      </ul>
      {first && !first.problem && !list.isFetching && options.length === 0 && <p className="small muted">{search ? t("picker.noMatch") : t("picker.none")}</p>}
      {list.hasNextPage && (
        <button type="button" className="link small" disabled={list.isFetchingNextPage} onClick={() => void list.fetchNextPage()}>{t("picker.more")}</button>
      )}
      {first?.account === "you" && identity && identity !== "starter" && !first.problem && <p className="small muted">{t("picker.yours")}</p>}
    </div>
  );
}
