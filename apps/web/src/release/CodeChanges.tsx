/** The workspace files that differ between what two versions run (FIX-14): how many, their names, and a file's own
 * lines when it is opened. Shown to the approvers of a release and where two versions are compared; the text needs
 * permission to read the workspace (the API enforces it). */
import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { apiFetch } from "../api/client";
import type { CodeChanges as Changes, CodeFileDiff } from "../api/generated";
import { useMe } from "../api/session";
import { t, useT } from "../i18n";
import { lineDiff } from "../workspace/diff";

const total = (c: Changes) => (c.added ?? 0) + (c.changed ?? 0) + (c.removed ?? 0);

/** One sentence for a dialog; "" when neither version uses workspace code. */
export function codeSummary(code: Changes | null | undefined): string {
  if (!code) return "";
  if (code.missing?.length) return t("release.code.missing", { versions: code.missing.join(", ") });
  const first = (code.files ?? []).slice(0, 5).map((f) => f.path).join(", ");
  const changed = total(code)
    ? t("release.code.sentence", { count: total(code), files: total(code) > 5 ? `${first}, …` : first })
    : t("release.code.none");
  return code.unpinned?.length ? `${changed} ${t("release.code.unpinned", { versions: code.unpinned.join(", ") })}` : changed;
}

function FileLines({ url }: { url: string }) {
  const t = useT();
  const q = useQuery({ queryKey: ["code-diff", url], queryFn: () => apiFetch<CodeFileDiff>(url) });
  const lines = useMemo(() => (q.data ? lineDiff(q.data.before ?? "", q.data.after ?? "") : []), [q.data]);
  if (q.isPending) return <p className="muted small" role="status">{t("common.loading")}</p>;
  if (q.isError) return <p className="error-text small" role="alert">{(q.error as Error).message}</p>;
  if (q.data.note) return <p className="muted small">{t("release.code.notShown", { why: q.data.note })}</p>;
  return (
    <div className="file-preview file-diff">
      <pre>{lines.map((l, i) => (
        <div key={i} className={`diff-${l.kind}`}>{l.kind === "add" ? "+ " : l.kind === "del" ? "- " : "  "}{l.text}</div>
      ))}</pre>
    </div>
  );
}

/** `before` and `after`: version ids (or `draft`), for the files' lines. */
export function CodeChanges({ code, wfId, before, after }: { code: Changes; wfId: string; before: string; after: string }) {
  const t = useT();
  const reads = useMe((s) => !s.me.permissions || s.me.permissions.includes("workspace.read"));
  const [open, setOpen] = useState<string | null>(null);
  const files = code.files ?? [];
  const more = total(code) - files.length;
  const word = { added: t("release.request.added"), changed: t("release.request.modified"), removed: t("release.request.removed") };
  return (
    <div data-testid="code-changes">
      {code.missing?.length ? <p className="warn-text small">{t("release.code.missing", { versions: code.missing.join(", ") })}</p>
        : <p className="small">{total(code)
          ? t("release.code.counts", { added: code.added ?? 0, changed: code.changed ?? 0, removed: code.removed ?? 0 })
          : t("release.code.none")}</p>}
      {code.unpinned?.length ? <p className="warn-text small">{t("release.code.unpinned", { versions: code.unpinned.join(", ") })}</p> : null}
      {files.length > 0 && (
        <ul className="small">
          {files.map((f) => (
            <li key={f.path}>
              <span className="muted">{word[f.change]}</span>{" "}
              {reads ? (
                <button type="button" className="link small" aria-expanded={open === f.path}
                  onClick={() => setOpen(open === f.path ? null : f.path)}><code>{f.path}</code></button>
              ) : <code>{f.path}</code>}
              {open === f.path && (
                <FileLines url={`/workflows/${wfId}/versions/${before}/diff/${after}/files/${f.path.split("/").map(encodeURIComponent).join("/")}`} />
              )}
            </li>
          ))}
          {more > 0 && <li className="muted">{t("release.code.more", { count: more })}</li>}
        </ul>
      )}
    </div>
  );
}
