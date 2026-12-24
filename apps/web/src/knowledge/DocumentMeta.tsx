/** A document's metadata: what a Search knowledge block's filter matches. Builders edit it, one field a line. */
import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { apiFetch } from "../api/client";
import type { DocumentOut } from "../api/generated";
import { t } from "../i18n";
import { formatMeta, type Meta, parseMeta } from "./meta";

export function DocumentMeta({ doc, base, builder, onChange }: { doc: DocumentOut; base: string; builder: boolean; onChange: () => void }) {
  const saved = formatMeta(doc.meta);
  const [draft, setDraft] = useState<string | null>(null); // null: not being edited
  const [wrong, setWrong] = useState<number | null>(null);
  const save = useMutation({
    mutationFn: (meta: Meta | null) => apiFetch(`${base}/documents/${doc.id}`, { method: "PATCH", json: { meta } }),
    onSuccess: () => { setDraft(null); onChange(); },
  });
  if (draft === null) {
    if (!saved && !builder) return null;
    return (
      <div className="row gap wrap small" data-testid="kb-meta">
        <span>{t("knowledge.meta.title")}</span>
        {saved ? <span className="kb-meta">{saved}</span> : <span className="muted">{t("knowledge.meta.none")}</span>}
        {builder && <button type="button" onClick={() => { setWrong(null); save.reset(); setDraft(saved); }}>{t("knowledge.meta.edit")}</button>}
      </div>
    );
  }
  const submit = () => {
    const read = parseMeta(draft);
    setWrong(read.wrong ?? null);
    if (read.wrong === undefined) save.mutate(Object.keys(read.meta).length ? read.meta : null);
  };
  return (
    <form className="column gap small" aria-label={t("knowledge.meta.title")} onSubmit={(e) => { e.preventDefault(); submit(); }}>
      <label className="column gap">
        <span>{t("knowledge.meta.title")}</span>
        <textarea rows={4} value={draft} placeholder={t("knowledge.meta.example")} onChange={(e) => setDraft(e.target.value)} />
      </label>
      <span className="muted">{t("knowledge.meta.how")}</span>
      {wrong !== null && <p className="error-box" role="alert">{t("knowledge.meta.wrong", { line: wrong })}</p>}
      {save.isError && <p className="error-box" role="alert">{save.error.message}</p>}
      <div className="row gap">
        <button type="submit" className="primary" disabled={save.isPending}>{t("common.save")}</button>
        <button type="button" onClick={() => setDraft(null)}>{t("common.cancel")}</button>
      </div>
    </form>
  );
}
