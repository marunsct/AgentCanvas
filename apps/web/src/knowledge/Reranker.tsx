/** The reranker a knowledge base's searches use (AIQ-07): none, one of the project's models, or a reranking service. */
import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { apiFetch } from "../api/client";
import type { KnowledgeBaseOut, RerankSpec } from "../api/generated";
import { useChatModels, useSecretNames } from "../api/queries";
import { t } from "../i18n";
import { ModelSelect } from "../ui/ModelSelect";

type Kind = "" | "model" | "http";
const EXAMPLE_URL = "https://api.cohere.com/v2/rerank";

/** The reranker in a few words. */
function inWords(r: RerankSpec | null | undefined): string {
  if (!r) return t("knowledge.rerank.off");
  if (r.kind === "model") return t("knowledge.rerank.byModel", { model: r.model ?? "" });
  return t("knowledge.rerank.byService", { url: r.url ?? "" });
}

export function Reranker({ kb, base, builder, onChange }: { kb: KnowledgeBaseOut; base: string; builder: boolean; onChange: () => void }) {
  const [editing, setEditing] = useState(false);
  if (!kb.rerank && !builder) return null;
  return (
    <div className="kb-rerank small" data-testid="kb-rerank">
      <div className="row gap wrap">
        <span>{t("knowledge.rerank.title")}</span>
        <strong>{inWords(kb.rerank)}</strong>
        {builder && !editing && <button type="button" onClick={() => setEditing(true)}>{t("knowledge.rerank.change")}</button>}
      </div>
      {editing && <RerankForm saved={kb.rerank ?? null} base={base} onClose={() => setEditing(false)} onSaved={() => { setEditing(false); onChange(); }} />}
    </div>
  );
}

function RerankForm({ saved, base, onClose, onSaved }: { saved: RerankSpec | null; base: string; onClose: () => void; onSaved: () => void }) {
  const [kind, setKind] = useState<Kind>(saved?.kind ?? "");
  const [chat, setChat] = useState(saved?.kind === "model" ? saved.model ?? "" : "");
  const [http, setHttp] = useState({
    url: saved?.url ?? "", format: saved?.format ?? "cohere", model: saved?.kind === "http" ? saved.model ?? "" : "", secret: saved?.api_key?.$secret ?? "",
  });
  const models = useChatModels();
  const secrets = useSecretNames();
  const names = [...new Set([...(secrets.data ?? []).map((s) => s.name), ...(http.secret ? [http.secret] : [])])].sort();
  const save = useMutation({
    mutationFn: (rerank: RerankSpec | null) => apiFetch(base, { method: "PATCH", json: { rerank } }),
    onSuccess: onSaved,
  });
  const spec = (): RerankSpec | null => {
    if (kind === "") return null;
    if (kind === "model") return { kind, model: chat };
    return {
      kind, url: http.url.trim(), format: http.format, ...(http.model.trim() ? { model: http.model.trim() } : {}),
      ...(http.secret ? { api_key: { $secret: http.secret } } : {}),
    };
  };
  const ready = kind === "" || (kind === "model" ? chat !== "" : http.url.trim() !== "");
  return (
    <form className="column gap kb-source-form" aria-label={t("knowledge.rerank.title")}
      onSubmit={(e) => { e.preventDefault(); if (ready) save.mutate(spec()); }}>
      <span className="muted">{t("knowledge.rerank.how")}</span>
      <select aria-label={t("knowledge.rerank.kind")} value={kind} onChange={(e) => setKind(e.target.value as Kind)}>
        <option value="">{t("knowledge.rerank.off")}</option>
        <option value="model">{t("knowledge.rerank.model")}</option>
        <option value="http">{t("knowledge.rerank.http")}</option>
      </select>
      {kind === "model" && (
        <>
          <ModelSelect label={t("knowledge.rerank.modelName")} options={models.data} loading={models.isPending} value={chat}
            empty={t("knowledge.rerank.pickModel")} onChange={setChat} />
          <span className="muted">{t("knowledge.rerank.modelCost")}</span>
        </>
      )}
      {kind === "http" && (
        <>
          <input aria-label={t("knowledge.rerank.url")} placeholder={EXAMPLE_URL} value={http.url}
            onChange={(e) => setHttp({ ...http, url: e.target.value })} />
          <div className="row gap wrap">
            <select aria-label={t("knowledge.rerank.format")} value={http.format}
              onChange={(e) => setHttp({ ...http, format: e.target.value === "tei" ? "tei" : "cohere" })}>
              <option value="cohere">{t("knowledge.rerank.cohere")}</option>
              <option value="tei">{t("knowledge.rerank.tei")}</option>
            </select>
            <input aria-label={t("knowledge.rerank.serviceModel")} placeholder={t("knowledge.rerank.serviceModel")} value={http.model}
              onChange={(e) => setHttp({ ...http, model: e.target.value })} />
            <select aria-label={t("knowledge.rerank.key")} value={http.secret} onChange={(e) => setHttp({ ...http, secret: e.target.value })}>
              <option value="">{t("knowledge.rerank.noKey")}</option>
              {names.map((n) => <option key={n} value={n}>{n}</option>)}
            </select>
            <Link to="/settings/secrets">{t("knowledge.rerank.addSecret")}</Link>
          </div>
          <span className="muted">{t("knowledge.rerank.httpSends")}</span>
        </>
      )}
      {save.isError && <p className="error-box" role="alert">{save.error.message}</p>}
      <div className="row gap">
        <button type="submit" className="primary" disabled={!ready || save.isPending}>{t("common.save")}</button>
        <button type="button" onClick={onClose}>{t("common.cancel")}</button>
      </div>
    </form>
  );
}
