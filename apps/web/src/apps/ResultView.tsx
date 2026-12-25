/** An app run's result (HELP-6): each output field the builder chose, shown as text, Markdown, a table, a file to
 * download or JSON, each with a Copy button. */
import { useState } from "react";
import type { ResultItem } from "../api/generated";
import { useT } from "../i18n";
import { formatSize } from "../ui/FilePicker";
import { Markdown } from "../ui/Markdown";
import { asText, cellText, fileRefs, tableColumns } from "./shape";

const MAX_ROWS = 200; // a longer table shows its first rows; Copy still takes them all

export function ResultView({ items, answer, onDownload }: {
  items: ResultItem[];
  /** shown when no output field has a value (the answer the run wrote) */
  answer?: string;
  onDownload?: (file: { kind: "file"; id: string; name: string; media_type: string; size: number }) => Promise<void>;
}) {
  const t = useT();
  if (!items.length) {
    return answer ? <div className="app-result" data-testid="app-result"><Markdown text={answer} /></div>
      : <p className="muted" data-testid="app-result">{t("result.none")}</p>;
  }
  return (
    <div className="app-result" data-testid="app-result">
      {items.map((item) => <ResultField key={item.field} item={item} onDownload={onDownload} />)}
    </div>
  );
}

function ResultField({ item, onDownload }: { item: ResultItem; onDownload?: Parameters<typeof ResultView>[0]["onDownload"] }) {
  const t = useT();
  const [copied, setCopied] = useState<string | null>(null);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(asText(item));
      setCopied(t("result.copied"));
    } catch {
      setCopied(t("result.copyFailed"));
    }
  };
  return (
    <section className="app-result-field" aria-label={item.label}>
      <div className="row gap">
        <h4>{item.label}</h4>
        <span className="spacer" />
        {item.kind !== "file" && <button type="button" className="small link" onClick={() => void copy()}>{t("common.copy")}</button>}
        {copied && <span className="muted small" role="status">{copied}</span>}
      </div>
      <Value item={item} onDownload={onDownload} />
    </section>
  );
}

function Value({ item, onDownload }: { item: ResultItem; onDownload?: Parameters<typeof ResultView>[0]["onDownload"] }) {
  const t = useT();
  const v = item.value as unknown;
  const [problem, setProblem] = useState<string | null>(null);
  switch (item.kind) {
    case "markdown":
      return <Markdown text={typeof v === "string" ? v : asText(item)} />;
    case "table": {
      const rows = Array.isArray(v) ? (v as Record<string, unknown>[]).filter((r) => r && typeof r === "object") : [];
      const cols = tableColumns(rows);
      return (
        <div className="table-scroll">
          <table className="data-table small">
            <thead><tr>{cols.map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
            <tbody>
              {rows.slice(0, MAX_ROWS).map((r, i) => <tr key={i}>{cols.map((c) => <td key={c}>{cellText(r[c])}</td>)}</tr>)}
            </tbody>
          </table>
          {rows.length > MAX_ROWS && <p className="muted small">{t("result.firstRows", { shown: MAX_ROWS, total: rows.length })}</p>}
        </div>
      );
    }
    case "file": {
      const files = fileRefs(v);
      if (!files.length) return <p className="muted small">{t("result.noFile")}</p>;
      return (
        <ul className="plain">
          {files.map((f) => (
            <li key={f.id} className="row gap">
              {onDownload
                ? <button type="button" className="small" onClick={() => onDownload(f).catch((e: unknown) => setProblem((e as Error).message))}>{t("result.download", { name: f.name })}</button>
                : <span>{f.name}</span>}
              <span className="muted small">{formatSize(f.size)}</span>
            </li>
          ))}
          {problem && <li className="error-text small" role="alert">{problem}</li>}
        </ul>
      );
    }
    case "json":
      return <pre className="mono small app-result-json">{JSON.stringify(v, null, 2)}</pre>;
    default:
      return <p className="app-result-text">{typeof v === "string" ? v : asText(item)}</p>;
  }
}
