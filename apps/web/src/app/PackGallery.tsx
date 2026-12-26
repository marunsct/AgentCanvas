/** The gallery (COMP-10): packs from the organisation's own gallery, the ones that come with the server or a public
 * gallery's, and pack files (.acpack).
 * A pack is reviewed before it is imported: what it needs, what it adds, and the code it brings, which has to be
 * accepted first. Importing runs nothing; the project's own files are kept. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router";
import { apiFetch } from "../api/client";
import type { GalleryEntry, GalleryOut, PackImported, PackPreview } from "../api/generated";
import { useCanOrg } from "../api/session";
import { useT } from "../i18n";
import { QueryStatus } from "../ui/QueryStatus";
import { confirmDialog, toast } from "../ui/dialog";
import { needsLines } from "./TemplatePreview";

export type PackSource = { archive: string } | { gallery_id: string };

/** A file's bytes as base64, in chunks (a spread of a large array overflows the call stack). */
export function toBase64(bytes: Uint8Array): string {
  let text = "";
  for (let i = 0; i < bytes.length; i += 0x8000) text += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(text);
}

/** The search over the gallery's entries: name, description, author, category and tags. Pure. */
export function filterEntries(items: GalleryEntry[], query: string): GalleryEntry[] {
  const q = query.trim().toLowerCase();
  if (!q) return items;
  return items.filter((i) => [i.name, i.description, i.author, i.category ?? "", ...(i.tags ?? [])]
    .some((s) => (s ?? "").toLowerCase().includes(q)));
}

export function PackGallery({ projectId }: { projectId: string }) {
  const admin = useCanOrg("admin");
  const t = useT();
  const qc = useQueryClient();
  const gallery = useQuery({ queryKey: ["gallery"], queryFn: () => apiFetch<GalleryOut>("/gallery") });
  const [query, setQuery] = useState("");
  const [source, setSource] = useState<PackSource | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const remove = useMutation({
    mutationFn: (id: string) => apiFetch(`/org/gallery/${id}`, { method: "DELETE" }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["gallery"] }),
  });
  const pick = async (file: File) => {
    setFileError(null);
    if (file.size > 5 * 1024 * 1024) { setFileError(`${file.name} is larger than 5 MB, the most a pack may be.`); return; }
    setSource({ archive: toBase64(new Uint8Array(await file.arrayBuffer())) });
  };
  const items = filterEntries(gallery.data?.items ?? [], query);
  const own = items.filter((i) => i.source === "organisation");
  const included = items.filter((i) => i.source === "included");
  const shared = items.filter((i) => i.source === "public");
  const card = (i: GalleryEntry) => (
    <li key={i.id}>
      <div className="card" data-testid={`gallery-${i.id}`}>
        <span className="card-kicker">{i.source === "organisation" ? "Your organisation" : i.source === "included" ? t("packs.included") : "Public gallery"}{i.category ? ` · ${i.category}` : ""}</span>
        <b>{i.name} <small className="muted">{i.version}</small></b>
        <span className="muted">{i.description}</span>
        {i.author && <small className="muted">by {i.author}{i.licence ? ` · ${i.licence}` : ""}</small>}
        {!!i.code?.length && <span className="card-kit small">Brings code: {i.code.length} file{i.code.length === 1 ? "" : "s"} to review</span>}
        <span className="row gap">
          <button type="button" className="small" data-testid={`gallery-open-${i.id}`} onClick={() => setSource({ gallery_id: i.id })}>Review and import…</button>
          {admin && i.source === "organisation" && (
            <button type="button" className="small link" disabled={remove.isPending} onClick={async () => {
              if (await confirmDialog({ title: `Remove ${i.name} ${i.version} from the gallery?`, confirm: "Remove", danger: true,
                body: "Workflows made from it stay as they are." })) remove.mutate(i.id);
            }}>Remove</button>
          )}
        </span>
      </div>
    </li>
  );
  return (
    <div className="gallery" data-testid="pack-gallery">
      <div className="gallery-tools row gap">
        <input type="search" className="gallery-search" placeholder="Search the gallery" aria-label="search the gallery"
          value={query} onChange={(e) => setQuery(e.target.value)} />
        <label className="button" htmlFor="pack-file">Import a pack file…</label>
        <input id="pack-file" type="file" accept=".acpack,application/zip" className="visually-hidden" data-testid="pack-file"
          onChange={(e) => { const f = e.target.files?.[0]; if (f) void pick(f); e.target.value = ""; }} />
      </div>
      {fileError && <p className="error-text" role="alert">{fileError}</p>}
      <QueryStatus q={gallery} what="the gallery" />
      {gallery.data && (
        <>
          <h4>Your organisation&apos;s packs</h4>
          {own.length ? <ul className="cards gallery-cards">{own.map(card)}</ul>
            : !(gallery.data.items ?? []).some((i) => i.source === "organisation")
              && <p className="muted small" data-testid="gallery-own-empty">None yet. {admin
                ? "Add a workflow from its Publish drawer (Share as a pack)."
                : "Admins add workflows the organisation shares."}</p>}
          {query.trim() && items.length === 0 && (gallery.data.items ?? []).length > 0 && (
            <div className="empty-state" data-testid="gallery-no-match">No pack matches “{query.trim()}”.{" "}
              <button type="button" className="link" onClick={() => setQuery("")}>Show all packs</button></div>
          )}
          {included.length > 0 && (
            <>
              <h4>{t("packs.included")}</h4>
              <p className="muted small">{t("packs.includedHelp")}</p>
              <ul className="cards gallery-cards" data-testid="gallery-included">{included.map(card)}</ul>
            </>
          )}
          {gallery.data.public && (
            <>
              <h4>Public gallery <small className="muted">{gallery.data.public}</small></h4>
              {gallery.data.public_error
                ? <p className="error-text small" data-testid="gallery-public-error">{gallery.data.public_error}</p>
                : <ul className="cards gallery-cards">{shared.map(card)}</ul>}
            </>
          )}
        </>
      )}
      {remove.error && <p className="error-text" role="alert">{(remove.error as Error).message}</p>}
      {source && <PackReview projectId={projectId} source={source} onClose={() => setSource(null)} />}
    </div>
  );
}

/** A pack before it is imported: what it is, needs and adds, its code to read, and Import. */
export function PackReview({ projectId, source, onClose }: { projectId: string; source: PackSource; onClose: () => void }) {
  const box = useRef<HTMLDivElement>(null);
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [accepted, setAccepted] = useState(false);
  const preview = useQuery({
    queryKey: ["pack-preview", projectId, source],
    queryFn: () => apiFetch<PackPreview>(`/projects/${projectId}/packs/inspect`, { method: "POST", json: source }),
    retry: false,
  });
  const run = useMutation({
    mutationFn: (p: PackPreview) => apiFetch<PackImported>(`/projects/${projectId}/packs/import`, {
      method: "POST", json: { ...source, accept_code: (p.code ?? []).length > 0 && accepted, sha256: p.sha256 },
    }),
    onSuccess: (wf) => {
      void qc.invalidateQueries({ queryKey: ["workflows"] });
      toast(wf.report?.length ? `Imported ${wf.name}. ${wf.report[0]}` : `Imported ${wf.name}.`);
      navigate(`/workflows/${wf.id}`);
    },
  });
  useEffect(() => { box.current?.querySelector<HTMLElement>("button")?.focus(); }, []);
  const p = preview.data;
  const lines = p ? needsLines({ needs: p.needs, kit: p.kit, sample_input: null }, null) : [];
  const code = p?.code ?? [], files = p?.files ?? [], leftOut = p?.left_out ?? [];
  const blocked = code.length > 0 && !accepted;
  return (
    <div className="dialog-overlay" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div ref={box} className="dialog template-preview" role="dialog" aria-modal="true" aria-labelledby="pack-title"
        onKeyDown={(e) => { if (e.key === "Escape") { e.stopPropagation(); onClose(); } }} data-testid="pack-review">
        <QueryStatus q={preview} what="the pack" />
        {p && (
          <>
            <span className="card-kicker">Pack{p.category ? ` · ${p.category}` : ""} · {p.version}</span>
            <h2 id="pack-title">{p.name}</h2>
            {(p.author || p.licence) && <p className="muted small">{p.author && `by ${p.author}`}{p.author && p.licence ? " · " : ""}{p.licence && `licence ${p.licence}`}</p>}
            <p className="dialog-body">{p.description}</p>
            {lines.length > 0 && (
              <>
                <h3>What it needs</h3>
                <dl className="tpl-needs" data-testid="pack-needs">
                  {lines.map((l) => <div key={l.label}><dt>{l.label}</dt><dd>{l.text}</dd></div>)}
                </dl>
              </>
            )}
            {files.some((f) => f.exists) && (
              <p className="small" data-testid="pack-kept">Your project has {files.filter((f) => f.exists).map((f) => f.path).join(", ")} already: yours are kept, the pack&apos;s are not imported.</p>
            )}
            {leftOut.length > 0 && (
              <details className="small"><summary>Not in the pack ({leftOut.length})</summary>
                <ul>{leftOut.map((x) => <li key={x}>{x}</li>)}</ul></details>
            )}
            {code.length > 0 && (
              <section className="notes" data-testid="pack-code">
                <h3>Code it brings</h3>
                <p className="small">Importing runs nothing, but this code runs when the workflow does (an event handler, when its event arrives). Read it first.</p>
                <ul className="small">{code.map((c) => <li key={c}><code>{c}</code></li>)}</ul>
                {files.filter((f) => f.code && f.content).map((f) => (
                  <details key={f.path} className="small"><summary><code>{f.path}</code></summary><pre className="json small pack-code">{f.content}</pre></details>
                ))}
                <label className="row gap small">
                  <input type="checkbox" checked={accepted} onChange={(e) => setAccepted(e.target.checked)} data-testid="pack-accept-code" />
                  I have read this code and want it in the project
                </label>
              </section>
            )}
          </>
        )}
        {run.error && <p className="error-text" role="alert">{(run.error as Error).message}</p>}
        <div className="dialog-actions">
          <button type="button" className="cancel" onClick={onClose}>Cancel</button>
          <button type="button" className="primary" data-testid="pack-import" disabled={!p || blocked || run.isPending}
            onClick={() => p && run.mutate(p)}>{run.isPending ? "Importing…" : "Import"}</button>
        </div>
      </div>
    </div>
  );
}
