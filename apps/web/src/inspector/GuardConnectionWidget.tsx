/** An External safety check block's connection (AIQ-02): one of the organisation's guard connections, picked by name
 * (Settings › Safety). A name none has stays, marked: an exported app may take it from its environment instead. */
import type { WidgetProps } from "@rjsf/utils";
import { Link } from "react-router";
import { useGuardConnections } from "../settings/OrgSafety";

export function GuardConnectionWidget(props: WidgetProps) {
  const { id, value, onChange, disabled, readonly } = props;
  const list = useGuardConnections();
  const name = typeof value === "string" ? value : "";
  const chosen = list.data?.find((c) => c.name === name);
  const known = !name || !list.data || Boolean(chosen);
  return (
    <>
      <select id={id} value={name} disabled={disabled || readonly} className={known ? "" : "invalid"}
        onChange={(e) => onChange(e.target.value || undefined)}>
        <option value="">— choose a service —</option>
        {!known && <option value={name}>{name} (not one of the organisation's guard connections)</option>}
        {(list.data ?? []).map((c) => (
          <option key={c.id} value={c.name}>{c.name} ({c.provider_label}{c.status === "failed" ? ", last test failed" : ""})</option>
        ))}
      </select>
      {chosen?.needs && <p className="small error-text">{chosen.needs}</p>}
      {list.data && list.data.length === 0 && (
        <p className="small muted">No guard connections yet: an admin adds them in <Link to="/settings/safety">Settings › Safety</Link>.</p>
      )}
    </>
  );
}
