/** Versions (M6-T1): save the draft as a version, compare a version with the draft on the canvas, restore it.
 * Publishing, sharing, triggers and exports are the Publish drawer's (PublishDrawer.tsx). */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiDownload, apiFetch } from "../api/client";
import type { DiffOut, ElementDiff, VersionOut } from "../api/generated";
import { can } from "../api/session";
import { useEditor } from "../editor/store";
import { useUi } from "../editor/ui";
import { CodeChanges } from "./CodeChanges";
import { ContractSection } from "./ContractSection";
import { QueryStatus } from "../ui/QueryStatus";
import { confirmDialog, toast } from "../ui/dialog";

/** A setting's value on one line; nothing there is said as such. */
function short(v: unknown): string {
  if (v === null || v === undefined || v === "") return "(empty)";
  const s = typeof v === "string" ? v : JSON.stringify(v);
  return s.length > 200 ? `${s.slice(0, 200)}…` : s;
}

export function VersionsPanel() {
  const wf = useEditor((s) => s.wf);
  const qc = useQueryClient();
  const [message, setMessage] = useState("");
  const [diff, setDiff] = useState<DiffOut | null>(null);
  const [downloadError, setDownloadError] = useState<string | null>(null);
  const [busy, setBusy] = useState<{ id: string; what: "compare" | "restore" } | null>(null); // the version being compared or restored
  const [actionError, setActionError] = useState<string | null>(null);
  const download = (path: string, name: string) => {
    setDownloadError(null);
    apiDownload(path, name).catch((e: Error) => setDownloadError(e.message));
  };
  const uiDiff = useUi((s) => s.diff);
  const key = ["versions", wf?.id];
  const versions = useQuery({ queryKey: key, enabled: Boolean(wf), queryFn: () => apiFetch<VersionOut[]>(`/workflows/${wf!.id}/versions`) });
  const save = useMutation({
    mutationFn: async () => {
      await useEditor.getState().flush();
      return apiFetch<VersionOut>(`/workflows/${wf!.id}/versions`, { method: "POST", json: { message } });
    },
    onSuccess: (v) => {
      setMessage("");
      void qc.invalidateQueries({ queryKey: key });
      toast(`Saved version ${v.semver}.`); // the form only emptied itself: nothing said it worked
    },
  });
  // compare and restore say they are working and say when they fail (a failure used to be silent)
  const busyWith = async (v: VersionOut, what: "compare" | "restore", work: () => Promise<void>) => {
    setBusy({ id: v.id, what });
    setActionError(null);
    try {
      await work();
    } catch (e) {
      setActionError(`Could not ${what} v${v.semver}: ${(e as Error).message}`);
    } finally {
      setBusy(null);
    }
  };
  const compare = (v: VersionOut) => busyWith(v, "compare", async () => {
    await useEditor.getState().flush();
    const d = await apiFetch<DiffOut>(`/workflows/${wf!.id}/versions/${v.id}/diff/draft`);
    setDiff(d);
    const ids = (e?: ElementDiff) => ({ added: e?.added ?? [], changed: (e?.changed ?? []).map((c) => c.id) });
    const n = ids(d.nodes), r = ids(d.resources);
    useUi.getState().setDiff({ against: v.semver, added: [...n.added, ...r.added], changed: [...n.changed, ...r.changed] });
  });
  const clear = () => { setDiff(null); useUi.getState().setDiff(null); };
  const restore = async (v: VersionOut) => {
    if (!(await confirmDialog({ title: `Replace the draft with v${v.semver}?`, body: "Undo is not available; save a version first.", confirm: "Replace the draft", danger: true }))) return;
    await busyWith(v, "restore", async () => {
      const { flush, version, load } = useEditor.getState();
      await flush();
      await apiFetch(`/workflows/${wf!.id}/versions/${v.id}/restore`, { method: "POST", version: useEditor.getState().version || version });
      clear();
      await load(wf!.id);
      toast(`Restored v${v.semver} as the draft.`);
    });
  };
  if (!wf) return null;
  return (
    <div className="panel-body versions-panel">
      <h3>Versions</h3>
      {can("builder") && <form className="row gap" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
        <input placeholder="What changed?" value={message} onChange={(e) => setMessage(e.target.value)} aria-label="version message" />
        <button type="submit" className="primary" disabled={save.isPending}>{save.isPending ? "Saving…" : "Save version"}</button>
      </form>}
      {save.error && <p className="error-text small">{(save.error as Error).message}</p>}
      <p className="muted small">
        Publishing, share links, triggers and exports are under{" "}
        <button type="button" className="link small" data-testid="versions-open-publish" onClick={() => useUi.getState().setPublish("api")}>Publish</button>.
      </p>
      {downloadError && <p className="error-text small" role="alert">{downloadError}</p>}
      {actionError && <p className="error-text small" role="alert">{actionError}</p>}
      {diff && uiDiff && ( // cleared on the canvas: the summary goes too
        <div className="diff-box" data-testid="diff-summary">
          <div className="row gap"><b>Draft vs v{uiDiff?.against}</b>: {diff.summary}
            <span className="spacer" /><button type="button" className="link small" onClick={clear}>clear</button></div>
          <ul className="small">
            {(diff.nodes?.changed ?? []).map((c) => (
              <li key={c.id}><code>{c.name ?? c.id}</code>
                <ul>{(c.fields ?? []).map((f) => (
                  <li key={f.path}>{f.path}: <del>{short(f.before)}</del> → <ins>{short(f.after)}</ins></li>
                ))}</ul>
              </li>
            ))}
            {(diff.nodes?.added ?? []).map((id) => <li key={id}>added <code>{wf.nodes.find((n) => n.id === id)?.name ?? id}</code></li>)}
            {(diff.nodes?.removed ?? []).map((id) => <li key={id} className="muted">removed <code>{id}</code></li>)}
          </ul>
          {diff.code && <CodeChanges code={diff.code} wfId={wf.id} before={diff.a} after={diff.b} />}
        </div>
      )}
      <QueryStatus q={versions} what="versions" />
      <ul className="version-list">
        {(versions.data ?? []).map((v) => (
          <li key={v.id} data-testid={`version-${v.semver}`}>
            <div className="row gap">
              <b>v{v.semver}</b><span className="muted small">{new Date(v.created_at).toLocaleString()}</span>
              <span className="spacer" />
              <button type="button" className="small" disabled={busy !== null} onClick={() => void compare(v)}>
                {busy?.id === v.id && busy.what === "compare" ? "Comparing…" : "Compare"}</button>
              {can("builder") && <button type="button" className="small" disabled={busy !== null} onClick={() => void restore(v)}>
                {busy?.id === v.id && busy.what === "restore" ? "Restoring…" : "Restore"}</button>}
              <button type="button" className="link small"
                onClick={() => download(`/workflows/${wf.id}/export.zip?version=${v.semver}`, `export-${v.semver}.zip`)}>
                ⬇ zip</button>
            </div>
            {v.message && <p className="small">{v.message}</p>}
            {(v.copilot_changes ?? []).map((c, i) => (
              <p key={i} className="small muted" data-testid="copilot-credit" title={`accepted ${new Date(c.accepted_at).toLocaleString()}`}>
                ✦ Copilot (accepted by {c.accepted_by_email ?? c.accepted_by}): {c.summary}
                {c.changes > 0 && ` · ${c.changes} change${c.changes === 1 ? "" : "s"}`}
              </p>
            ))}
          </li>
        ))}
      </ul>
      {versions.data?.length === 0 && <p className="muted">No versions yet. A version freezes the workflow and its workspace code.</p>}
      <ContractSection wfId={wf.id} against={uiDiff?.against ?? null} />
    </div>
  );
}
