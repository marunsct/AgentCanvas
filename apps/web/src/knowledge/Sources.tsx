/** Knowledge sources (COMP-6, COMP-7, COMP-9): the Google Drive folders, SharePoint libraries, Confluence spaces and S3
 * bucket prefixes a knowledge base keeps in step with.
 * A sync adds new files, replaces changed ones and removes deleted ones; it runs on a schedule or by hand.
 * An app's source may mirror its permissions (COMP-8): runs then find only what their person may open there. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router";
import { apiFetch, SLOW_REQUEST_TIMEOUT_MS } from "../api/client";
import type { FolderOut, SourceOut, SyncResult } from "../api/generated";
import { useSecretNames } from "../api/queries";
import { canOrg } from "../api/session";
import { confirmDialog } from "../ui/dialog";
import { RECRAWL_CHOICES, sharePointPlace, sourceKind, syncSummary } from "./knowledge";
import { latestError } from "../settings/latest";

const errorText = (e: unknown) => (e instanceof Error ? e.message : String(e));

export function Sources({ kbId, builder, onChange }: { kbId: string; builder: boolean; onChange: () => void }) {
  const qc = useQueryClient();
  const base = `/knowledge/${kbId}/sources`;
  const sources = useQuery({ queryKey: ["knowledge", "sources", kbId], queryFn: () => apiFetch<SourceOut[]>(base) });
  const [adding, setAdding] = useState<"google_drive" | "sharepoint" | "confluence" | "s3" | null>(null);
  const done = () => { void qc.invalidateQueries({ queryKey: ["knowledge", "sources", kbId] }); onChange(); };
  const create = useMutation({
    mutationFn: (body: Record<string, unknown>) => apiFetch<SourceOut>(base, { method: "POST", json: body }),
    onSuccess: (src) => { setAdding(null); done(); sync.mutate(src.id); },
  });
  const patch = useMutation({
    mutationFn: ({ id, ...body }: { id: string } & SourcePatch) => apiFetch(`${base}/${id}`, { method: "PATCH", json: body }),
    onSuccess: (_, body) => {
      done();
      if (body.mirror_permissions) sync.mutate(body.id); // hidden until a sync reads who may open each file
    },
  });
  const admin = canOrg("admin");
  const sync = useMutation({
    mutationFn: (id: string) => apiFetch<SyncResult>(`${base}/${id}/sync`, { method: "POST", timeoutMs: SLOW_REQUEST_TIMEOUT_MS }),
    onSettled: done,
  });
  const remove = useMutation({ mutationFn: (id: string) => apiFetch(`${base}/${id}`, { method: "DELETE" }), onSuccess: done });
  const error = latestError(create, patch, sync, remove);
  const list = sources.data ?? [];
  if (!builder && list.length === 0) return null;

  return (
    <section className="kb-sources" aria-label="sources" data-testid="kb-sources">
      <div className="row gap wrap">
        <strong>Sources</strong>
        <span className="muted small">Folders whose files this knowledge base keeps in step with.</span>
      </div>
      {list.length > 0 && (
        <table className="memory-table">
          <thead><tr><th>Source</th><th>Documents</th><th>Sync</th><th>Who finds its files</th><th>Last sync</th><th /></tr></thead>
          <tbody>
            {list.map((s) => (
              <tr key={s.id} data-testid="kb-source">
                <td>{s.name} <span className="muted small">· {sourceKind(s.connector)}</span></td>
                <td>{s.documents}</td>
                <td>
                  {builder ? (
                    <select aria-label={`sync ${s.name}`} value={s.every_hours ?? ""} disabled={patch.isPending}
                      onChange={(e) => patch.mutate({ id: s.id, every_hours: e.target.value ? Number(e.target.value) : null })}>
                      {RECRAWL_CHOICES.map((c) => <option key={c.label} value={c.hours ?? ""}>{c.hours === null ? "By hand" : c.label}</option>)}
                      {s.every_hours !== null && !RECRAWL_CHOICES.some((c) => c.hours === s.every_hours) && (
                        <option value={s.every_hours}>Every {s.every_hours} hours</option>
                      )}
                    </select>
                  ) : (s.every_hours ? `Every ${s.every_hours} hours` : "By hand")}
                </td>
                <td>
                  {s.connector === "s3" ? <span className="muted small">Every run</span> : admin ? (
                    <select aria-label={`who finds ${s.name}`} value={accessChoice(s)} disabled={patch.isPending}
                      title="Mirror the app's permissions: a run finds only the files the person who started it may open there"
                      onChange={async (e) => {
                        const choice = ACCESS_CHOICES.find((c) => c.value === e.target.value);
                        if (!choice) return;
                        if (choice.body.mirror_permissions && !s.mirror_permissions && !(await confirmDialog({
                          title: `Mirror the permissions of ${s.name}?`,
                          body: "Its files are hidden from every run until a sync has read who may open each one. A sync starts now.",
                          confirm: "Mirror permissions",
                        }))) return;
                        patch.mutate({ id: s.id, ...choice.body });
                      }}>
                      {ACCESS_CHOICES.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
                    </select>
                  ) : <span className="small">{ACCESS_CHOICES.find((c) => c.value === accessChoice(s))?.label}</span>}
                </td>
                <td className="muted small" data-testid="kb-source-last">{s.running ? "Syncing…" : syncSummary(s.last)}</td>
                <td className="row gap wrap">
                  {builder && (
                    <button type="button" disabled={s.running || (sync.isPending && sync.variables === s.id)}
                      onClick={() => sync.mutate(s.id)}>
                      {sync.isPending && sync.variables === s.id ? "Syncing…" : "Sync now"}
                    </button>
                  )}
                  {builder && (
                    <button type="button" aria-label={`remove source ${s.name}`} onClick={async () => {
                      if (await confirmDialog({ title: `Stop following ${s.name}?`, body: `Its ${s.documents} documents are removed from this knowledge base. The files stay where they are.`, confirm: "Remove", danger: true })) remove.mutate(s.id);
                    }}>Remove</button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {list.some((s) => s.last?.failed.length) && (
        <details className="small">
          <summary>Files that could not be added</summary>
          <ul>
            {list.flatMap((s) => (s.last?.failed ?? []).map((f) => <li key={`${s.id}-${f.name}`}>{s.name}: {f.name}: {f.error}</li>))}
          </ul>
        </details>
      )}
      {error != null && <p className="error-box" role="alert">{errorText(error)}</p>}
      {builder && adding === null && (
        <div className="row gap wrap">
          <button type="button" onClick={() => setAdding("google_drive")}>Add a Google Drive folder…</button>
          <button type="button" onClick={() => setAdding("sharepoint")}>Add a SharePoint library…</button>
          <button type="button" onClick={() => setAdding("confluence")}>Add a Confluence space…</button>
          <button type="button" onClick={() => setAdding("s3")}>Add an S3 bucket…</button>
        </div>
      )}
      {adding === "google_drive" && <DriveForm saving={create.isPending} onAdd={(body) => create.mutate(body)} onCancel={() => setAdding(null)} />}
      {adding === "sharepoint" && <SharePointForm saving={create.isPending} onAdd={(body) => create.mutate(body)} onCancel={() => setAdding(null)} />}
      {adding === "confluence" && <ConfluenceForm saving={create.isPending} onAdd={(body) => create.mutate(body)} onCancel={() => setAdding(null)} />}
      {adding === "s3" && <S3Form saving={create.isPending} onAdd={(body) => create.mutate(body)} onCancel={() => setAdding(null)} />}
    </section>
  );
}

type SourcePatch = { every_hours?: number | null; mirror_permissions?: boolean; service_access?: "everyone" | "all" };

/** Who finds a source's files (COMP-8): every run, or each person what they may open in the app (and runs no person
 * started either the files everyone may read, or all). */
const ACCESS_CHOICES: { value: string; label: string; body: SourcePatch }[] = [
  { value: "open", label: "Every run", body: { mirror_permissions: false } },
  { value: "mirror", label: "Who may open it in the app", body: { mirror_permissions: true, service_access: "everyone" } },
  { value: "mirror-all", label: "Who may open it; unattended runs all", body: { mirror_permissions: true, service_access: "all" } },
];

function accessChoice(s: SourceOut): string {
  if (!s.mirror_permissions) return "open";
  return s.service_access === "all" ? "mirror-all" : "mirror";
}

/** Pick a folder of the organisation's Google Drive service connection: browse into folders, or paste an id. */
function DriveForm({ saving, onAdd, onCancel }: { saving: boolean; onAdd: (body: Record<string, unknown>) => void; onCancel: () => void }) {
  const admin = canOrg("admin");
  const [trail, setTrail] = useState<FolderOut[]>([]); // the folders opened, from My Drive down
  const [pasted, setPasted] = useState("");
  const here = trail.at(-1) ?? null;
  const folders = useQuery({
    queryKey: ["connector-browse", "google_drive", here?.id ?? ""],
    queryFn: () => apiFetch<FolderOut[]>(`/connectors/google_drive/browse${here ? `?path=${encodeURIComponent(here.id)}` : ""}`),
    enabled: admin,
  });
  if (!admin) {
    return (
      <p className="callout" role="status">
        A Google Drive folder is read with the organisation's service connection, so an admin adds it.{" "}
        <button type="button" onClick={onCancel}>Close</button>
      </p>
    );
  }
  const id = pasted.trim() || here?.id || "";
  const name = pasted.trim() ? pasted.trim() : here?.name ?? "";
  return (
    <div className="column gap kb-source-form" aria-label="Google Drive folder">
      <span className="small muted">
        Files are read with the organisation's Google Drive service connection
        (<Link to="/settings/connectors">Settings › Connectors</Link>): Docs, Sheets, Slides, PDF, Word, text and Markdown,
        in this folder and the folders inside it.
      </span>
      <div className="row gap wrap small">
        <button type="button" className="link" onClick={() => setTrail([])}>My Drive</button>
        {trail.map((f, i) => (
          <span key={f.id}>› <button type="button" className="link" onClick={() => setTrail(trail.slice(0, i + 1))}>{f.name}</button></span>
        ))}
      </div>
      {folders.isError && <p className="error-box" role="alert">{errorText(folders.error)}</p>}
      <ul className="kb-folders" data-testid="kb-folders">
        {folders.data?.map((f) => (
          <li key={f.id}><button type="button" className="link" onClick={() => setTrail([...trail, f])}>{f.name}</button></li>
        ))}
        {folders.data?.length === 0 && <li className="muted small">No folders inside.</li>}
      </ul>
      <label className="row gap small">
        <span>Or a folder id</span>
        <input aria-label="folder id" placeholder="the end of the folder's address" value={pasted} onChange={(e) => setPasted(e.target.value)} />
      </label>
      <div className="row gap wrap">
        <button type="button" className="primary" disabled={!id || saving}
          onClick={() => onAdd({ connector: "google_drive", name, config: { folder_id: id } })}>
          {here || pasted.trim() ? `Follow ${name}` : "Follow My Drive"}
        </button>
        <button type="button" onClick={onCancel}>Cancel</button>
      </div>
    </div>
  );
}

/** Pick a space of the organisation's Confluence service connection: its pages are read as HTML. */
function ConfluenceForm({ saving, onAdd, onCancel }: { saving: boolean; onAdd: (body: Record<string, unknown>) => void; onCancel: () => void }) {
  const admin = canOrg("admin");
  const [space, setSpace] = useState<FolderOut | null>(null);
  const spaces = useQuery({
    queryKey: ["connector-browse", "confluence", ""],
    queryFn: () => apiFetch<FolderOut[]>("/connectors/confluence/browse"),
    enabled: admin,
  });
  if (!admin) {
    return (
      <p className="callout" role="status">
        A Confluence space is read with the organisation's service connection, so an admin adds it.{" "}
        <button type="button" onClick={onCancel}>Close</button>
      </p>
    );
  }
  return (
    <div className="column gap kb-source-form" aria-label="Confluence space">
      <span className="small muted">
        Pages are read with the organisation's Confluence service connection
        (<Link to="/settings/connectors">Settings › Connectors</Link>); attachments are not read.
      </span>
      {spaces.isError && <p className="error-box" role="alert">{errorText(spaces.error)}</p>}
      <ul className="kb-folders" data-testid="kb-confluence">
        {spaces.data?.map((f) => (
          <li key={f.id}>
            <button type="button" className="link" aria-pressed={space?.id === f.id} onClick={() => setSpace(f)}>{f.name}</button>
          </li>
        ))}
        {spaces.data?.length === 0 && <li className="muted small">The service connection sees no spaces.</li>}
      </ul>
      <div className="row gap wrap">
        <button type="button" className="primary" disabled={!space || saving}
          onClick={() => space && onAdd({ connector: "confluence", name: space.name, config: { space_id: space.id } })}>
          {space ? `Follow ${space.name}` : "Pick a space"}
        </button>
        <button type="button" onClick={onCancel}>Cancel</button>
      </div>
    </div>
  );
}

/** Pick a document library of the organisation's SharePoint service connection (a site, then one of its libraries,
 * then optionally a folder), or paste a library's id. */
function SharePointForm({ saving, onAdd, onCancel }: { saving: boolean; onAdd: (body: Record<string, unknown>) => void; onCancel: () => void }) {
  const admin = canOrg("admin");
  const [trail, setTrail] = useState<FolderOut[]>([]); // the site, library and folders opened, from the top down
  const [pasted, setPasted] = useState("");
  const here = trail.at(-1) ?? null;
  const entries = useQuery({
    queryKey: ["connector-browse", "sharepoint", here?.id ?? ""],
    queryFn: () => apiFetch<FolderOut[]>(`/connectors/sharepoint/browse${here ? `?path=${encodeURIComponent(here.id)}` : ""}`),
    enabled: admin,
  });
  if (!admin) {
    return (
      <p className="callout" role="status">
        A SharePoint library is read with the organisation's service connection, so an admin adds it.{" "}
        <button type="button" onClick={onCancel}>Close</button>
      </p>
    );
  }
  const place = pasted.trim() ? sharePointPlace(pasted.trim()) : here ? sharePointPlace(here.id) : null;
  const config = place && !place.site ? (place.folder_id ? { drive_id: place.drive_id, folder_id: place.folder_id } : { drive_id: place.drive_id }) : null;
  const name = pasted.trim() || trail.filter((t) => !sharePointPlace(t.id).site).map((t) => t.name).join(" › ");
  const level = !here ? "Sites" : sharePointPlace(here.id).site ? "Document libraries" : "Folders";
  return (
    <div className="column gap kb-source-form" aria-label="SharePoint library">
      <span className="small muted">
        Files are read with the organisation's SharePoint and OneDrive service connection
        (<Link to="/settings/connectors">Settings › Connectors</Link>): Word, PDF, text, Markdown, CSV, HTML and JSON,
        in the whole library or in one folder and the folders inside it.
      </span>
      <div className="row gap wrap small">
        <button type="button" className="link" onClick={() => setTrail([])}>Sites</button>
        {trail.map((f, i) => (
          <span key={f.id}>› <button type="button" className="link" onClick={() => setTrail(trail.slice(0, i + 1))}>{f.name}</button></span>
        ))}
      </div>
      <span className="small muted">{level}</span>
      {entries.isError && <p className="error-box" role="alert">{errorText(entries.error)}</p>}
      <ul className="kb-folders" data-testid="kb-sharepoint">
        {entries.data?.map((f) => (
          <li key={f.id}><button type="button" className="link" onClick={() => setTrail([...trail, f])}>{f.name}</button></li>
        ))}
        {entries.data?.length === 0 && <li className="muted small">Nothing inside.</li>}
      </ul>
      <label className="row gap small">
        <span>Or a library id</span>
        <input aria-label="library id" placeholder="b!… (List document libraries gives it)" value={pasted} onChange={(e) => setPasted(e.target.value)} />
      </label>
      <div className="row gap wrap">
        <button type="button" className="primary" disabled={!config || saving}
          onClick={() => config && onAdd({ connector: "sharepoint", name, config })}>
          {config ? `Follow ${name}` : "Open a library to follow it"}
        </button>
        <button type="button" onClick={onCancel}>Cancel</button>
      </div>
    </div>
  );
}

/** An S3-compatible bucket and prefix, with its keys in two of the project's secrets. */
function S3Form({ saving, onAdd, onCancel }: { saving: boolean; onAdd: (body: Record<string, unknown>) => void; onCancel: () => void }) {
  const secrets = useSecretNames();
  const names = [...new Set((secrets.data ?? []).map((s) => s.name))].sort();
  const [f, setF] = useState({ bucket: "", region: "us-east-1", prefix: "", endpoint: "", path_style: false, key: "", secret: "" });
  const set = (k: keyof typeof f, v: string | boolean) => setF({ ...f, [k]: v });
  const ready = f.bucket && f.key && f.secret;
  const submit = () => onAdd({
    connector: "s3",
    config: {
      bucket: f.bucket.trim(), region: f.region.trim(), prefix: f.prefix.trim(), path_style: f.path_style,
      ...(f.endpoint.trim() ? { endpoint: f.endpoint.trim() } : {}),
      access_key_id: { $secret: f.key }, secret_access_key: { $secret: f.secret },
    },
  });
  return (
    <form className="column gap kb-source-form" aria-label="S3 bucket" onSubmit={(e) => { e.preventDefault(); if (ready) submit(); }}>
      <div className="row gap wrap">
        <input aria-label="bucket" placeholder="Bucket" value={f.bucket} onChange={(e) => set("bucket", e.target.value)} />
        <input aria-label="region" placeholder="Region" value={f.region} onChange={(e) => set("region", e.target.value)} />
        <input aria-label="prefix" placeholder="Prefix, e.g. handbook/ (optional)" value={f.prefix} onChange={(e) => set("prefix", e.target.value)} />
      </div>
      <div className="row gap wrap">
        <input aria-label="endpoint" placeholder="Endpoint for MinIO, R2… (optional)" value={f.endpoint} onChange={(e) => set("endpoint", e.target.value)} />
        <label className="row gap small"><input type="checkbox" checked={f.path_style} onChange={(e) => set("path_style", e.target.checked)} /> Path-style addresses</label>
      </div>
      <div className="row gap wrap small">
        <span>Keys from the project's secrets:</span>
        <select aria-label="access key id secret" value={f.key} onChange={(e) => set("key", e.target.value)}>
          <option value="">Access key id…</option>
          {names.map((n) => <option key={n} value={n}>{n}</option>)}
        </select>
        <select aria-label="secret access key secret" value={f.secret} onChange={(e) => set("secret", e.target.value)}>
          <option value="">Secret access key…</option>
          {names.map((n) => <option key={n} value={n}>{n}</option>)}
        </select>
        <Link to="/settings/secrets">Add a secret…</Link>
      </div>
      <div className="row gap wrap">
        <button type="submit" className="primary" disabled={!ready || saving}>Follow the bucket</button>
        <button type="button" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}
