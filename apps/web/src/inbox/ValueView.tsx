/** A value someone is asked to approve, to read (N6): text as text, with its line breaks and safe Markdown
 * (ui/Markdown: no HTML passes through, links open as elsewhere), an object as labelled fields, a list as a list. */
import { useT } from "../i18n";
import { Markdown } from "../ui/Markdown";
import { fieldLabel, isEmpty, isFields } from "./value";

const DEEP = 4; // deeper than this a structure is shown as JSON

export function ValueView({ value, depth = 0 }: { value: unknown; depth?: number }) {
  const t = useT();
  if (isEmpty(value)) return <span className="muted">{t("inbox.value.empty")}</span>;
  if (typeof value === "string") return <Markdown text={value} />;
  if (typeof value === "boolean") return <>{value ? t("common.yes") : t("common.no")}</>;
  if (typeof value !== "object" || value === null) return <>{String(value)}</>;
  if (depth >= DEEP) return <pre className="json small">{JSON.stringify(value, null, 2)}</pre>;
  if (Array.isArray(value)) {
    return <ul className="value-list">{value.map((v, i) => <li key={i}><ValueView value={v} depth={depth + 1} /></li>)}</ul>;
  }
  if (!isFields(value)) return null;
  return (
    <dl className="value-fields">
      {Object.entries(value).map(([name, v]) => (
        <div key={name}><dt title={name}>{fieldLabel(name)}</dt><dd><ValueView value={v} depth={depth + 1} /></dd></div>
      ))}
    </dl>
  );
}
