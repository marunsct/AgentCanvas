/** Share a deployment with people (S23): a public chat page behind a link, and a chat widget for any website. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { apiFetch } from "../api/client";
import type { DeploymentOut, ShareOut } from "../api/generated";
import { rich, t, useT } from "../i18n";
import { embedSnippet } from "../share/share";
import { confirmDialog } from "../ui/dialog";

async function copy(text: string, done: (msg: string) => void) {
  try {
    await navigator.clipboard.writeText(text);
    done(t("common.copied"));
  } catch {
    done(t("common.copyFailed"));
  }
}

export function ShareSection({ deployment }: { deployment: DeploymentOut }) {
  const t = useT();
  const qc = useQueryClient();
  const key = ["share", deployment.id];
  const share = useQuery({ queryKey: key, queryFn: () => apiFetch<ShareOut>(`/deployments/${deployment.id}/share`) });
  const [title, setTitle] = useState("");
  const [greeting, setGreeting] = useState("");
  const [suggestions, setSuggestions] = useState("");
  const [sites, setSites] = useState("");
  const [aiNotice, setAiNotice] = useState("");
  const [note, setNote] = useState<string | null>(null);
  const seeded = useRef<string | null>(null); // the deployment the form was filled from
  const seed = (d: ShareOut) => {
    setTitle(d.title);
    setGreeting(d.greeting);
    setSuggestions(d.suggestions.join("\n"));
    setSites(d.frame_origins.join("\n"));
    setAiNotice(d.ai_notice);
  };
  // fill the form once per deployment and after a save of its fields, not on every refetch: the switch and a
  // new link update the query too, and that must not wipe what is being typed
  useEffect(() => {
    if (!share.data || seeded.current === deployment.id) return;
    seeded.current = deployment.id;
    seed(share.data);
  }, [share.data, deployment.id]);
  // the default wording changes with the deployment's system record: follow it unless the notice is being reworded
  const served = useRef<string | undefined>(undefined);
  useEffect(() => {
    const now = share.data?.ai_notice;
    if (now === undefined) return;
    const before = served.current; // read now: the updater below runs after the ref has moved on
    if (before !== undefined && now !== before) setAiNotice((typed) => (typed === before ? now : typed));
    served.current = now;
  }, [share.data?.ai_notice]);
  const save = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      apiFetch<ShareOut>(`/deployments/${deployment.id}/share`, { method: "PUT", json: body }),
    onMutate: (body) => { // the switch moves at once
      setNote(null); // what the last save said
      if (typeof body.enabled === "boolean") qc.setQueryData<ShareOut>(key, (d) => (d ? { ...d, enabled: body.enabled as boolean } : d));
    },
    onSuccess: (out, body) => {
      qc.setQueryData(key, out);
      if ("title" in body) seed(out); // said beside its button
      else setNote(t("shareLink.saved"));
    },
    onError: () => { void qc.invalidateQueries({ queryKey: key }); },
  });
  const regenerate = useMutation({
    mutationFn: () => apiFetch<ShareOut>(`/deployments/${deployment.id}/share/regenerate`, { method: "POST" }),
    onSuccess: (out) => { qc.setQueryData(key, out); setNote(t("shareLink.newMade")); },
  });
  const id = `share-${deployment.id}`;
  const data = share.data;
  const url = data?.path ? `${location.origin}${data.path}` : ""; // no path until the link is first saved
  const saving = "title" in (save.variables ?? {}); // the Save button's: its failure is said there, not above the form
  const error = (share.error ?? (saving ? null : save.error) ?? regenerate.error) as Error | null;
  return (
    <details className="connect share-box small" data-section="website" data-testid={`share-${deployment.environment}`}>
      <summary>{t("shareLink.title")}</summary>
      <p>
        {t("shareLink.intro")}
      </p>
      {error && <p className="error-text" role="alert">{error.message}</p>}
      {data && (
        <>
          <label className="row gap share-toggle">
            <input type="checkbox" checked={data.enabled} disabled={save.isPending} data-testid="share-enabled"
                   onChange={(e) => save.mutate({ enabled: e.target.checked })} />
            {t("shareLink.enable")}
          </label>
          <label className="row gap share-toggle">
            <input type="checkbox" checked={Boolean(data.voice)} disabled={save.isPending} data-testid="share-voice"
                   onChange={(e) => save.mutate({ voice: e.target.checked })} />
            {t("shareLink.voice")}
          </label>
          {data.voice && (
            <p className="muted small" data-testid="share-voice-note">
              {t("shareLink.voiceNote")}
            </p>
          )}
          <label htmlFor={`${id}-title`}>{t("shareLink.pageTitle")}</label>
          <input id={`${id}-title`} value={title} maxLength={120} onChange={(e) => setTitle(e.target.value)} />
          <label htmlFor={`${id}-greeting`}>{t("shareLink.greeting")}</label>
          <textarea id={`${id}-greeting`} value={greeting} maxLength={2000} placeholder={t("shareLink.greetingPlaceholder")}
                    onChange={(e) => setGreeting(e.target.value)} />
          <label htmlFor={`${id}-suggestions`}>{t("shareLink.suggestions")}</label>
          <textarea id={`${id}-suggestions`} value={suggestions} onChange={(e) => setSuggestions(e.target.value)} />
          <label htmlFor={`${id}-sites`}>{t("shareLink.sites")}</label>
          <textarea id={`${id}-sites`} value={sites} data-testid="share-sites"
                    placeholder="https://www.example.com" // i18n-ignore: an example address
                    onChange={(e) => setSites(e.target.value)} />
          <label htmlFor={`${id}-ai-notice`}>{t("shareLink.notice")}</label>
          <input id={`${id}-ai-notice`} value={aiNotice} maxLength={200} data-testid="share-ai-notice"
                 aria-describedby={`${id}-ai-notice-help`} aria-invalid={!aiNotice.trim() || undefined}
                 onChange={(e) => setAiNotice(e.target.value)} />
          <p id={`${id}-ai-notice-help`} className={aiNotice.trim() ? "muted" : "error-text"}>
            {aiNotice.trim()
              ? t("shareLink.noticeHelp")
              : t("shareLink.noticeEmpty")}
          </p>
          <p className="muted">
            {data.frame_origins.length === 0
              ? t("shareLink.anySite")
              : t("shareLink.theseSites")}
            {" "}{t("shareLink.siteFormat", { site: "https://example.com", subdomains: "https://*.example.com" })}
          </p>
          {data.inputs.length > 1 && (
            <>
              <label htmlFor={`${id}-input`}>{t("shareLink.goTo")}</label>
              <select id={`${id}-input`} value={data.input_field ?? ""} disabled={save.isPending}
                      onChange={(e) => save.mutate({ input_field: e.target.value })}>
                {/* "" lets the server pick, and keeps picking if a later version renames the inputs */}
                <option value="">{t("shareLink.picked")}</option>
                {data.inputs.map((f) => <option key={f} value={f}>{f}</option>)}
              </select>
            </>
          )}
          <p className="muted" data-testid="share-input">
            {data.input.field
              ? rich("shareLink.input", { field: <code className="inline">{data.input.field}</code>, chat: data.input.chat ? "yes" : "no" })
              : t("shareLink.noInput")}
          </p>
          <div className="row gap">
            <button type="button" className="small" disabled={save.isPending || !aiNotice.trim()} onClick={() => save.mutate({
              title, greeting, suggestions: suggestions.split("\n").map((s) => s.trim()).filter(Boolean).slice(0, 6),
              frame_origins: sites.split("\n").map((s) => s.trim()).filter(Boolean), ai_notice: aiNotice.trim(),
            })}>{t("common.save")}</button>
            {saving && save.isSuccess && <span className="muted" role="status">{t("shareLink.saved")}</span>}
          </div>
          {saving && save.error && <p className="error-text" role="alert">{(save.error as Error).message}</p>}
          {data.enabled && data.token && (
            <>
              <p id={`${id}-link`} className="connect-label">{t("shareLink.link")}</p>
              <code className="mono" aria-labelledby={`${id}-link`} data-testid="share-link">{url}</code>
              <div className="row gap">
                <button type="button" className="small" onClick={() => void copy(url, setNote)}>{t("shareLink.copyLink")}</button>
                <a className="small" href={url} target="_blank" rel="noopener noreferrer">{t("shareLink.open")}</a>
                <button type="button" className="small" disabled={regenerate.isPending} onClick={async () => {
                  if (await confirmDialog({ title: t("shareLink.newTitle"), body: t("shareLink.newBody"), confirm: t("shareLink.newConfirm"), danger: true })) regenerate.mutate();
                }}>{t("shareLink.new")}</button>
              </div>
              <p id={`${id}-embed`} className="connect-label">{t("shareLink.embed", { tag: "</body>" })}</p>
              <pre className="json small" aria-labelledby={`${id}-embed`} data-testid="share-embed">{embedSnippet(location.origin, data.token)}</pre>
              <button type="button" className="small" onClick={() => void copy(embedSnippet(location.origin, data.token ?? ""), setNote)}>{t("shareLink.copySnippet")}</button>
            </>
          )}
          {note && <p className="muted" role="status">{note}</p>}
        </>
      )}
    </details>
  );
}
