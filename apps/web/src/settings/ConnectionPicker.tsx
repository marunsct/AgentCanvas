/** Choosing one of the organisation's service connections to a business app by its name (FIX-12): support@ or sales@ in
 * Gmail, a sandbox or production in Salesforce. Used by the business app blocks and the app triggers; an admin adds,
 * names and scopes them in ServiceConnections.tsx. With one connection there is nothing to choose. */
import type { WidgetProps } from "@rjsf/utils";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { apiFetch } from "../api/client";
import type { UsableConnectionOut } from "../api/generated";
import { PROJECT_ID } from "../api/queries";
import { t, useT } from "../i18n";
import { statusText, type Status } from "./businessConnectors";

export const USABLE_KEY = ["connector-connections"];
const NONE: UsableConnectionOut[] = [];

/** The connections to `connector` this project may use. */
export function useUsableConnections(connector: string | undefined): { list: UsableConnectionOut[]; loaded: boolean } {
  const q = useQuery({
    queryKey: [...USABLE_KEY, PROJECT_ID],
    queryFn: () => apiFetch<UsableConnectionOut[]>(`/projects/${PROJECT_ID}/connector-connections`),
  });
  const loaded = Array.isArray(q.data);
  return { list: loaded ? (q.data ?? NONE).filter((c) => c.connector === connector) : NONE, loaded };
}

/** "Sales (production only) · default". */
function label(c: UsableConnectionOut): string {
  const where = c.environments ? t("connections.nameOnly", { name: c.name, environments: c.environments.join(", ") }) : c.name;
  return c.is_default ? t("connections.nameDefault", { name: where }) : where;
}

/** The names to choose from. Nothing at all while the app has one connection and none is chosen. */
export function ConnectionSelect({ connector, value, onChange, disabled, id }: {
  connector: string | undefined; value: string; onChange: (name: string | undefined) => void; disabled?: boolean; id?: string;
}) {
  const t = useT();
  const { list, loaded } = useUsableConnections(connector);
  if (!value && list.length < 2) return null;
  const known = !value || !loaded || list.some((c) => c.name === value);
  return (
    <select id={id} aria-label={t("connections.choose")} value={value} disabled={disabled} className={known ? "" : "invalid"}
      onChange={(e) => onChange(e.target.value || undefined)}>
      <option value="">{list.some((c) => c.is_default) ? t("connections.useDefault") : t("connections.chooseOne")}</option>
      {!known && <option value={value}>{t("connections.notUsable", { name: value })}</option>}
      {list.map((c) => <option key={c.name} value={c.name}>{label(c)}</option>)}
    </select>
  );
}

/** The inspector's field (format `connector_connection`): only for a block that acts as the service connection, always or (auto) when
 * nobody starts its runs. */
export function ConnectorConnectionWidget(props: WidgetProps) {
  const t = useT();
  const { connector, identity } = (props.registry.formContext ?? {}) as { connector?: string; identity?: string };
  const value = typeof props.value === "string" ? props.value : "";
  const { list, loaded } = useUsableConnections(connector);
  const readonly = props.disabled || props.readonly;
  if (identity !== "service" && identity !== "auto") {
    return (
      <p className="small muted">
        {t("connections.onlyService")}{" "}
        {value && !readonly && <button type="button" className="link small" onClick={() => props.onChange(undefined)}>{t("connections.clear", { name: value })}</button>}
      </p>
    );
  }
  return (
    <>
      <ConnectionSelect id={props.id} connector={connector} value={value} disabled={readonly} onChange={props.onChange} />
      {!value && loaded && list.length < 2 && (
        <p className="small muted">{list.length ? t("connections.onlyOne", { name: list[0].name }) : t("connections.noneYet")}</p>
      )}
    </>
  );
}

/** Under a block that names its connection: the state of that one (the panel's own is the default's). */
export function NamedConnection({ connector, title, name }: { connector: string; title: string; name: string }) {
  const t = useT();
  const { list, loaded } = useUsableConnections(connector);
  const found = list.find((c) => c.name === name);
  if (!loaded) return null;
  if (!found) return <p className="small error-text" role="note">{t("connections.notHere", { name, app: title })}</p>;
  const status = found.status as Status;
  return (
    <p className="small">
      <span className={`badge ${status === "active" ? "ok" : "warn"}`}>{statusText(status)}</span>{" "}
      {t("connections.named", { name, app: title })} <Link to="/settings/connectors">{t("connections.manage")}</Link>
    </p>
  );
}
