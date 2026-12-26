/** The organisation library in the Workspace (DEV-9b): which version this project pins (its files are the read-only
 * copy under `org/`), pinning another one, and publishing a file of the project as a new version. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiFetch } from "../api/client";
import { PROJECT_ID } from "../api/queries";
import { useCan } from "../api/session";
import { confirmDialog, promptDialog, toast } from "../ui/dialog";

interface LibraryBlock { kind: "tool" | "block" | "script"; name: string; import_path?: string; type?: string | null }
interface LibraryVersion { tag: string; message: string; created_at: string; blocks: LibraryBlock[] }
interface LibraryPage { items?: LibraryVersion[]; next_cursor?: string | null }
export interface LibraryPin {
  tag?: string | null;
  latest?: string | null;
  update_available?: boolean;
  available?: boolean;
  modified?: boolean;
  blocks?: LibraryBlock[];
  missing_requirements?: string[];
}

/** Where the library's read-only copy lives in a project's workspace. */
export const LIBRARY_DIR = "org/";
/** Folders whose files may go into the library (a project's shared ones, or a workflow's own `flows/<wf>/…`). */
const PUBLISHABLE = /^(flows\/[a-z][a-z0-9_]*\/)?(tools|nodes|scripts)\/.+\.(py|mjs)$/;
export const publishable = (path: string): boolean => PUBLISHABLE.test(path) && !path.endsWith("__init__.py");

const base = () => `/projects/${PROJECT_ID}`;

function refresh(qc: ReturnType<typeof useQueryClient>) {
  for (const key of ["library-pin", "library-versions", "files", "workspace-catalog", "node-types"]) {
    void qc.invalidateQueries({ queryKey: [key] });
  }
}

export function LibraryPanel() {
  const qc = useQueryClient();
  const canBuild = useCan("builder"); // everyone sees which version is pinned; builders change it
  const pin = useQuery({ queryKey: ["library-pin", PROJECT_ID], queryFn: () => apiFetch<LibraryPin>(`${base()}/library`) });
  const versions = useQuery({
    queryKey: ["library-versions"], queryFn: () => apiFetch<LibraryPage>("/org/library?limit=50"),
  });
  const [chosen, setChosen] = useState("");
  const current = pin.data?.tag ?? null;
  const items = Array.isArray(versions.data?.items) ? versions.data.items : [];
  const change = useMutation({
    mutationFn: (tag: string | null) => apiFetch<LibraryPin>(`${base()}/library`, { method: "PUT", json: { tag } }),
    onSuccess: (out) => {
      toast(out.tag ? `Pinned the organisation library's ${out.tag}` : "No library version pinned");
      setChosen("");
      refresh(qc);
    },
  });
  const askPin = async (tag: string) => {
    const v = items.find((i) => i.tag === tag);
    const ok = await confirmDialog({
      title: `Pin the organisation library's ${tag}?`, confirm: "Pin",
      body: <>Its files replace the <code>{LIBRARY_DIR}</code> folder of this project, as one change you can see in the
        workspace's history.{v?.message ? <> What changed: {v.message}</> : null} Workflows that use the library run
        with this version's code from now on.</>,
    });
    if (ok) change.mutate(tag);
  };
  const askUnpin = async () => {
    if (await confirmDialog({
      title: "Pin no library version?", confirm: "Remove the copy", danger: true,
      body: <>The <code>{LIBRARY_DIR}</code> folder is removed. Steps that use the library's code stop working until a
        version is pinned again.</>,
    })) change.mutate(null);
  };
  if (!pin.data && !versions.data) return null;
  const blocks = Array.isArray(pin.data?.blocks) ? pin.data.blocks : [];
  return (
    <section className="library-panel" aria-label="Organisation library" data-testid="library-panel">
      <h4 className="tree-head">Organisation library{" "}
        <span className="muted small">{current ? `${current} pinned` : "no version pinned"}</span></h4>
      {current && pin.data?.update_available && (
        <p className="small" data-testid="library-update">A newer version is out: {pin.data.latest}.
          {canBuild && <>{" "}<button type="button" className="link" onClick={() => void askPin(String(pin.data?.latest))}>Pin {pin.data.latest}</button></>}</p>
      )}
      {current && pin.data?.available === false && (
        <p className="small muted">{current} was removed from the library; this project keeps its copy.</p>
      )}
      {current && pin.data?.modified && (
        <p className="small warn-text">The files in <code>{LIBRARY_DIR}</code> are not {current}&apos;s any more: pin it again to put them back.</p>
      )}
      {(pin.data?.missing_requirements ?? []).length > 0 && (
        <p className="small warn-text" data-testid="library-requirements">The library&apos;s code needs{" "}
          {(pin.data?.missing_requirements ?? []).join(", ")}: add {(pin.data?.missing_requirements ?? []).length > 1 ? "them" : "it"} to
          {" "}<code>requirements.txt</code>.</p>
      )}
      {current && blocks.length > 0 && (
        <p className="small muted">{blocks.map((b) => b.name).join(", ")}: in the palette under Organisation library.</p>
      )}
      {items.length > 0 ? canBuild && (
        <div className="row gap wrap">
          <select aria-label="library version" value={chosen} onChange={(e) => setChosen(e.target.value)} data-testid="library-version">
            <option value="">Choose a version…</option>
            {items.map((v) => (
              <option key={v.tag} value={v.tag}>{v.tag}{v.tag === current ? " (pinned)" : ""}{v.message ? ` — ${v.message.slice(0, 60)}` : ""}</option>
            ))}
          </select>
          <button type="button" disabled={!chosen || chosen === current || change.isPending} onClick={() => void askPin(chosen)}>Pin</button>
          {current && <button type="button" className="link small" disabled={change.isPending} onClick={() => void askUnpin()}>Unpin</button>}
        </div>
      ) : (
        <p className="small muted">Your organisation&apos;s library has no version yet.{canBuild && <> Open a tool, custom block or script and
          choose <b>Publish to library…</b> to start it.</>}</p>
      )}
      {change.error && <p className="error-text small" role="alert">{(change.error as Error).message}</p>}
    </section>
  );
}

/** "Publish to library…" for one file of the project: a new version with the newest one's files plus this one. */
export function PublishToLibrary({ path }: { path: string }) {
  const qc = useQueryClient();
  const publish = useMutation({
    mutationFn: (body: { tag: string; message: string }) =>
      apiFetch<LibraryVersion>(`${base()}/library/versions`, { method: "POST", json: { ...body, paths: [path], base: "latest" } }),
    onSuccess: (out) => { toast(`Published ${out.tag} of the organisation library`); refresh(qc); },
    onError: (e) => toast(`Not published: ${(e as Error).message}`, "info"),
  });
  const ask = async () => {
    const tag = (await promptDialog({
      title: "Publish to the organisation library", confirm: "Publish",
      body: <>A new version of the library: the newest version&apos;s files with <code>{path}</code> added or replaced.
        Every project of the organisation can then pin it; none changes until someone does. Library code imports the
        library (<code>org.…</code>) or its neighbours relatively, not this project&apos;s own code.</>,
      input: { label: "Version tag", placeholder: "v2", required: true },
    }))?.trim();
    if (!tag) return;
    const message = await promptDialog({
      title: `What changed in ${tag}?`, confirm: "Publish", input: { label: "Message (optional)", placeholder: "Adds the CRM lookup tool" },
    });
    if (message === null) return;
    publish.mutate({ tag, message: message.trim() });
  };
  return (
    <button type="button" onClick={() => void ask()} disabled={publish.isPending} data-testid="publish-to-library"
      title="Share this file with every project of the organisation as a new library version">Publish to library…</button>
  );
}
