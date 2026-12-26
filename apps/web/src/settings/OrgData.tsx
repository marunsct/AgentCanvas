/** Settings › Organisation › General (admins): the organisation's data (E-7). Export everything as a zip, built in
 * the background and downloaded once through a short-lived link; delete the organisation, suspended at once and
 * deleted for good after a grace period that can be taken back. Legal holds (SEC-6a) keep data from retention,
 * erasure and deletion while a legal matter is open. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiDownload, apiFetch } from "../api/client";
import type { DeletionOut, ExportLinkOut, ExportOut, LegalHoldOut, LegalHoldPage } from "../api/generated";
import { useCanOrg, useMe, usePermission } from "../api/session";
import { confirmDialog, promptDialog, toast } from "../ui/dialog";

const when = (iso: string | null) => (iso ? new Date(iso).toLocaleString() : "");
const mb = (n: number | null) => (n == null ? "" : `${(n / 1024 / 1024).toFixed(1)} MB`);

export function OrgData() {
  const admin = useCanOrg("admin");
  const name = useMe((s) => s.me.org_names?.[s.me.org_id]) ?? "";
  const qc = useQueryClient();
  const exports = useQuery({
    queryKey: ["org-exports"], enabled: admin,
    queryFn: () => apiFetch<ExportOut[]>("/org/export"),
    // poll while one is being built
    refetchInterval: (q) => (q.state.data?.some((e) => e.status === "queued" || e.status === "building") ? 3000 : false),
  });
  const deletion = useQuery({ queryKey: ["org-deletion"], enabled: admin, queryFn: () => apiFetch<DeletionOut>("/org/deletion") });
  const start = useMutation({
    mutationFn: () => apiFetch<ExportOut>("/org/export", { method: "POST" }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["org-exports"] }),
  });
  const download = useMutation({
    mutationFn: (id: string) => apiFetch<ExportLinkOut>(`/org/export/${id}/link`, { method: "POST" }),
    onSuccess: (link) => {
      window.location.assign(`/api${link.path}`);  // the link needs no sign-in: the browser downloads it itself
      void qc.invalidateQueries({ queryKey: ["org-exports"] });
    },
  });
  const remove = useMutation({
    mutationFn: (body: { confirm: string; reason: string }) => apiFetch<DeletionOut>("/org", { method: "DELETE", json: body }),
    onSuccess: (d) => { qc.setQueryData(["org-deletion"], d); toast(`The organisation will be deleted on ${when(d.delete_after)}`); },
  });
  const keep = useMutation({
    mutationFn: () => apiFetch<DeletionOut>("/org/deletion", { method: "DELETE" }),
    onSuccess: (d) => { qc.setQueryData(["org-deletion"], d); toast("The deletion was taken back"); },
  });
  if (!admin) return null;
  const latest = exports.data?.[0];
  const busy = latest && (latest.status === "queued" || latest.status === "building");
  const ask = async () => {
    const typed = await promptDialog({
      title: "Delete the organisation?",
      body: "Everyone loses access at once and every run stops. After the grace period everything is deleted for good: projects, workflows, conversations, memories, files, the audit log. Until then an admin can take it back here. Export the data first if you need it.",
      confirm: "Next", danger: true,
      input: { label: `Type the organisation's name: ${name}`, required: true },
    });
    if (typed == null) return;
    if (typed.trim() !== name) { toast("The name did not match: nothing was deleted", "info"); return; }
    const reason = await promptDialog({
      title: "Why is it deleted?", confirm: "Delete the organisation", danger: true,
      input: { label: "Reason (kept in the audit log)", placeholder: "e.g. contract ended", required: true },
    });
    if (reason && reason.trim()) remove.mutate({ confirm: name, reason: reason.trim() });
  };
  const error = (start.error ?? download.error ?? remove.error ?? keep.error) as Error | null;
  // first while it is on: taking it back is what the page is opened for then
  const scheduled = deletion.data?.scheduled && (
    <div role="status" data-testid="deletion-scheduled">
      <p>Suspended: nobody can use it. It will be deleted for good on <b>{when(deletion.data.delete_after)}</b>.</p>
      <button type="button" className="primary" disabled={keep.isPending} onClick={async () => {
        if (await confirmDialog({ title: "Take the deletion back?", body: "The organisation opens again as it was. Runs that were stopped stay stopped.", confirm: "Take it back" })) keep.mutate();
      }}>Take the deletion back</button>
    </div>
  );
  return (
    <section className="settings-card danger-zone" aria-label="The organisation's data">
      <h2>The organisation's data</h2>
      {scheduled}
      <h3>Export</h3>
      <p className="muted small">
        A zip of everything the organisation holds (no keys or secrets), built in the background. It downloads once and
        is deleted after a day.
      </p>
      <div className="row gap">
        <button type="button" disabled={start.isPending || Boolean(busy)} onClick={() => start.mutate()}>Export everything</button>
        {latest && <span className="small" data-testid="export-status">
          {busy && "Building the export…"}
          {latest.status === "ready" && <>Ready ({mb(latest.size)}), until {when(latest.expires_at)}{" "}
            <button type="button" className="link" disabled={download.isPending} onClick={() => download.mutate(latest.id)}>Download</button></>}
          {latest.status === "downloaded" && "Downloaded: export again for another copy"}
          {latest.status === "expired" && "The last export expired"}
          {latest.status === "failed" && <span className="error-text">The export failed: {latest.error}</span>}
        </span>}
      </div>
      {!scheduled && <>
        <h3>Delete the organisation</h3>
        <p className="muted small">Suspended at once, deleted for good after a grace period (7 days unless your operator set another).</p>
        <button type="button" className="danger" disabled={remove.isPending} onClick={ask}>Delete the organisation…</button>
      </>}
      {error && <p role="alert" className="error-text small">{error.message}</p>}
    </section>
  );
}

type Scope = LegalHoldOut["scope"];
const SCOPES: { value: Scope; label: string; target: string }[] = [
  { value: "org", label: "The whole organisation", target: "" },
  { value: "project", label: "A project", target: "Project id (prj_…)" },
  { value: "workflow", label: "A workflow", target: "Workflow id (wf_…)" },
  { value: "deployment", label: "A deployment", target: "Deployment id (dep_…)" },
  { value: "user", label: "A member", target: "User id (usr_…)" },
  { value: "end_user", label: "A deployment's end user", target: "The user_id sent to the deployment API" },
];
const HOLDS = ["legal-holds"];

export function holdLabel(h: LegalHoldOut): string {
  const scope = SCOPES.find((s) => s.value === h.scope)?.label ?? h.scope;
  return h.scope === "org" ? scope : `${scope}: ${h.target_id}`;
}

/** Settings › Organisation › General › Legal holds: what is kept, why, and since when; place and release holds. */
export function LegalHolds() {
  const allowed = usePermission("legal.hold");
  const qc = useQueryClient();
  const [scope, setScope] = useState<Scope>("org");
  const [target, setTarget] = useState("");
  const [reason, setReason] = useState("");
  const holds = useQuery({ queryKey: HOLDS, enabled: allowed, queryFn: () => apiFetch<LegalHoldPage>("/org/legal-holds?limit=200") });
  const place = useMutation({
    mutationFn: (body: { scope: Scope; target_id: string | null; reason: string }) =>
      apiFetch<LegalHoldOut>("/org/legal-holds", { method: "POST", json: body }),
    onSuccess: (h) => {
      toast(`Placed a legal hold on ${holdLabel(h).toLowerCase()}`);
      setTarget(""); setReason("");
      void qc.invalidateQueries({ queryKey: HOLDS });
    },
  });
  const release = useMutation({
    mutationFn: ({ id, why }: { id: string; why: string }) =>
      apiFetch<LegalHoldOut>(`/org/legal-holds/${id}/release`, { method: "POST", json: { reason: why } }),
    onSuccess: () => { toast("The hold was released"); void qc.invalidateQueries({ queryKey: HOLDS }); },
  });
  if (!allowed) return null;
  const needs = SCOPES.find((s) => s.value === scope)?.target ?? "";
  const ready = reason.trim() !== "" && (scope === "org" || target.trim() !== "");
  const submit = () => place.mutate({ scope, target_id: scope === "org" ? null : target.trim(), reason: reason.trim() });
  const free = async (h: LegalHoldOut) => {
    const why = await promptDialog({
      title: "Release the legal hold?",
      body: `Retention, erasure and deletion apply again to what only this hold kept (${holdLabel(h).toLowerCase()}).`,
      confirm: "Release", danger: true,
      input: { label: "Why (kept in the audit log)", placeholder: "e.g. the matter closed", required: true },
    });
    if (why && why.trim()) release.mutate({ id: h.id, why: why.trim() });
  };
  const active = holds.data?.items ?? [];
  const error = (place.error ?? release.error) as Error | null;
  return (
    <section className="settings-card" aria-label="Legal holds">
      <h2>Legal holds</h2>
      <p className="muted small">
        While a hold is on, what it covers is not deleted: retention leaves it (and the audit log is kept whole),
        data-subject erasure of a held person is refused, and held projects, workflows and conversations cannot be
        deleted. Nor can the organisation, while any hold is on. Holds stop no runs; placing and releasing one is
        recorded in the audit log.
      </p>
      {active.length > 0
        ? <ul className="legal-holds" aria-label="legal holds in force" data-testid="legal-holds">
            {active.map((h) => (
              <li key={h.id} className="row gap">
                <span><b>{holdLabel(h)}</b>: {h.reason} <span className="muted small">since {new Date(h.created_at).toLocaleDateString()}</span></span>
                <span className="spacer" />
                <button type="button" className="link small" disabled={release.isPending} onClick={() => void free(h)}>Release</button>
              </li>
            ))}
          </ul>
        : holds.isSuccess && <p className="small" data-testid="no-legal-holds">No legal hold is in force.</p>}
      <div className="row gap wrap">
        <select aria-label="What to hold" value={scope} onChange={(e) => setScope(e.target.value as Scope)}>
          {SCOPES.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
        </select>
        {scope !== "org" && <input aria-label={needs} placeholder={needs} value={target} onChange={(e) => setTarget(e.target.value)} />}
        <input aria-label="Reason" placeholder="The matter, e.g. Case 2026-17" value={reason} onChange={(e) => setReason(e.target.value)} />
        <button type="button" disabled={!ready || place.isPending} onClick={submit}>Place a hold</button>
      </div>
      {error && <p role="alert" className="error-text small">{error.message}</p>}
    </section>
  );
}

/** Settings › You › Your data: download what the organisation holds about you (GDPR Art. 15 and 20). */
export function MyData() {
  const save = useMutation({
    mutationFn: () => apiDownload("/me/export", "agentcanvas-my-data.json"),
  });
  return (
    <section className="settings-card" aria-label="Your data">
      <h2>Your data</h2>
      <p className="muted small">
        Your account and memberships, and in this organisation your API tokens (never the secret), sign-ins, Copilot
        chats, the conversations you started, your decisions, memories, files and audit entries, as one JSON file.
        Downloading it is recorded in the audit log.
      </p>
      <button type="button" disabled={save.isPending} onClick={() => save.mutate()}>Download my data</button>
      {save.isError && <p role="alert" className="error-text small">{(save.error as Error).message}</p>}
    </section>
  );
}
