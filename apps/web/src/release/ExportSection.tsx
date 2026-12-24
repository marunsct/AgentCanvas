/** Export (S16): pick a version and where it will run; see what that needs before downloading the deploy kit.
 * S22: or pick another framework (preview, through Agent Spec) and see what does not carry over. */
import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { apiDownload, apiFetch } from "../api/client";
import { useAgentFrameworks, useFrameworks } from "../api/queries";
import { useEditor } from "../editor/store";
import { rich, useT } from "../i18n";
import { portability } from "../ir/portability";
import type { BridgesOut, ExportPlanOut, GitHubPushOut, VersionOut } from "../api/generated";
import { QueryStatus } from "../ui/QueryStatus";
import { GitSync } from "./GitSync";

type Item = { name?: string; host?: string; port?: number; why?: string; where?: string; what?: string; install?: string; optional?: boolean };
type Prerequisites = {
  label: string; summary: string; tools: Item[]; keys: Item[]; deploy_settings: Item[]; hosts: Item[]; sizing: string;
  database: { needed: boolean; why: string; where: string; shared: boolean };
  knowledge?: { name: string; found: boolean }[]; // the knowledge bases the workflow searches
};

export function ExportSection({ wfId, versions }: { wfId: string; versions: VersionOut[] }) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const [version, setVersion] = useState("");
  const [target, setTarget] = useState("local");
  // "" = the workflow's own framework; "fw:<id>" another installed one; "<bridge id>" through Agent Spec (S22)
  const [framework, setFramework] = useState("");
  const [error, setError] = useState<string | null>(null);
  const wf = useEditor((s) => s.wf);
  const { data: frameworks = [] } = useFrameworks();
  const { data: agents = [] } = useAgentFrameworks();
  const own = wf?.framework ?? "langchain";
  const fits = wf ? portability(wf, frameworks, new Set(agents.filter((a) => !a.hosted).map((a) => a.id))) : [];
  const as = framework.startsWith("fw:") ? framework.slice(3) : framework ? null : own; // a framework project
  const bridgeId = as === null ? framework : "";
  // a service with the deploy kit and "where it will run": every framework's project (DEV-11), not the Echo demo
  // engine or an Agent Spec preview
  const service = as !== null && as !== "echo";
  const label = (id: string) => frameworks.find((f) => f.id === id)?.label ?? id;
  const query = new URLSearchParams({
    target, ...(version ? { version } : {}), ...(as && as !== own ? { framework: as } : {}),
  }).toString();
  const only = version ? `?version=${encodeURIComponent(version)}` : "";
  const plan = useQuery({
    queryKey: ["export-plan", wfId, version, target, as],
    enabled: open && service,
    queryFn: () => apiFetch<ExportPlanOut>(`/workflows/${wfId}/export/plan?${query}`),
  });
  const bridges = useQuery({
    queryKey: ["bridges", wfId, version],
    enabled: open,
    queryFn: () => apiFetch<BridgesOut>(`/workflows/${wfId}/bridges${only}`),
  });
  const bridge = bridges.data?.targets.find((b) => b.id === bridgeId);
  const p = plan.data?.prerequisites as Prerequisites | undefined;
  const download = () => {
    setError(null);
    const done = bridgeId
      ? apiDownload(`/workflows/${wfId}/bridges/${bridgeId}/export.zip${only}`, `export-${version || "draft"}-${bridgeId}.zip`)
      : apiDownload(`/workflows/${wfId}/export.zip?${query}`, `export-${version || "draft"}-${service ? target : as}.zip`);
    done.catch((e: Error) => setError(e.message));
  };

  if (!open) {
    return (
      <p className="small">
        <button type="button" className="link" data-testid="export-open" onClick={() => setOpen(true)}>
          {t("export.open")}</button>
      </p>
    );
  }
  return (
    <section className="export-box" aria-label={t("export.title")} data-testid="export-box">
      <div className="row gap">
        <b>{t("export.title")}</b><span className="spacer" />
        <button type="button" className="link small" onClick={() => setOpen(false)}>{t("export.close")}</button>
      </div>
      <p className="small muted">
        {t("export.intro")}
      </p>
      <label htmlFor="export-version">{t("export.version")}</label>
      <select id="export-version" value={version} onChange={(e) => setVersion(e.target.value)}>
        <option value="">{t("export.draft")}</option>
        {/* i18n-ignore: a version number and its own note */}
        {versions.map((v) => <option key={v.id} value={v.semver}>v{v.semver}{v.message ? `: ${v.message}` : ""}</option>)}
      </select>
      <label htmlFor="export-framework">{t("export.framework")}</label>
      <select id="export-framework" value={framework} onChange={(e) => setFramework(e.target.value)}>
        <option value="">{own === "echo" ? t("export.ownProject", { framework: label(own) }) : t("export.ownService", { framework: label(own) })}</option>
        {fits.some((f) => f.id !== own) && (
          <optgroup label={t("export.others")}>
            {fits.filter((f) => f.id !== own).map((f) => (
              <option key={f.id} value={`fw:${f.id}`} disabled={!f.ok}>
                {f.ok ? f.label : t("export.cannotRun", { framework: f.label, blockers: f.blockers.map((b) => b.name).join(", ") })}
              </option>
            ))}
          </optgroup>
        )}
        {(bridges.data?.targets ?? []).length > 0 && (
          <optgroup label={t("export.bridges")}>
            {(bridges.data?.targets ?? []).map((b) => (
              <option key={b.id} value={b.id}>{b.runs ? t("export.bridge", { framework: b.label }) : t("export.bridgeNeedsWork", { framework: b.label })}</option>
            ))}
          </optgroup>
        )}
      </select>
      <QueryStatus q={bridges} what={t("export.bridgesWhat")} />
      {bridge && <BridgeGaps bridge={bridge} notOffered={bridges.data?.not_offered ?? []} />}
      {as && !service && (
        <p className="small muted" data-testid="export-framework-note">
          {t("export.noteProject", { framework: label(as) })}
        </p>
      )}
      {service && as !== own && (
        <p className="small muted" data-testid="export-framework-note">
          {t("export.noteService", { framework: label(as ?? own) })}
        </p>
      )}
      {service && (
        <>
          <label htmlFor="export-target">{t("export.target")}</label>
          <select id="export-target" value={target} onChange={(e) => setTarget(e.target.value)}>
            {(plan.data?.targets ?? [{ id: "local", label: t("export.local") }]).map((x) => (
              <option key={x.id} value={x.id}>{x.label}</option>
            ))}
          </select>
          <QueryStatus q={plan} what={t("export.planWhat")} />
        </>
      )}
      {service && p && (
        <div className="export-needs small" data-testid="export-needs">
          <p>{p.summary}</p>
          <h4>{t("export.needs")}</h4>
          <ul>
            {p.tools.map((x) => <li key={x.name}><b>{x.name}</b>{x.optional ? ` (${t("export.optional")})` : ""}: {x.why}</li>)}
            {p.keys.map((k) => <li key={k.name}><code>{k.name}</code>: {k.where}</li>)}
            {p.deploy_settings.map((d) => <li key={d.name}><code>{d.name}</code>: {d.what}</li>)}
            <li>
              {rich("export.database", {
                needed: p.database.needed ? <b>{t("export.needed")}</b> : t("export.optional"), why: p.database.why, where: p.database.where,
              })}
            </li>
          </ul>
          {(p.knowledge ?? []).length > 0 && (
            <>
              <h4>{t("export.knowledge")}</h4>
              <ul data-testid="export-knowledge">
                {(p.knowledge ?? []).map((k) => (
                  <li key={k.name}>
                    <code>{k.name}</code>:{" "}
                    {k.found
                      ? t("export.knowledgeIncluded")
                      : <b className="error-text">{t("export.knowledgeMissing", { file: `knowledge/${k.name}.jsonl` })}</b>}
                  </li>
                ))}
              </ul>
            </>
          )}
          {p.hosts.length > 0 && (
            <>
              <h4>{t("export.hosts")}</h4>
              <ul>{p.hosts.map((h) => <li key={h.host}><code>{h.host}</code>: {h.why}</li>)}</ul>
            </>
          )}
          <p className="muted">{p.sizing} {rich("export.doctor", { command: <code>make doctor</code> /* i18n-ignore: a command */ })}</p>
        </div>
      )}
      <div className="row gap">
        <button type="button" className="primary" data-testid="export-download" onClick={download}>{t("export.download")}</button>
      </div>
      {error && <p className="error-text small" role="alert">{error}</p>}
      {as === own && <GitHubPush wfId={wfId} version={version} target={target} />}
      {as === own && <GitSync wfId={wfId} version={version} target={target} />}
    </section>
  );
}

/** S22: what does not carry over to another framework; "must fix" items stop the flow from running there. */
function BridgeGaps({ bridge, notOffered }: { bridge: BridgesOut["targets"][number]; notOffered: BridgesOut["not_offered"] }) {
  const t = useT();
  const must = bridge.gaps.filter((g) => g.blocks);
  const differs = bridge.gaps.filter((g) => !g.blocks);
  return (
    <div className="export-needs small" data-testid="bridge-gaps">
      <p>
        <b>{t("export.preview")}</b> {bridge.summary} {t("export.previewHolds", { packages: bridge.packages.join(", ") })}
      </p>
      {must.length > 0 ? (
        <>
          <h4>{t("export.mustFix")}</h4>
          <ul>{must.map((g) => <li key={g.text}>{g.text}</li>)}</ul>
        </>
      ) : <p>{t("export.nothingStops")}</p>}
      {differs.length > 0 && (
        <>
          <h4>{t("export.differs")}</h4>
          <ul>{differs.map((g) => <li key={g.text}>{g.text}</li>)}</ul>
        </>
      )}
      <p className="muted">
        {t("export.notOffered", { list: notOffered.map((n) => `${n.label} (${n.why})`).join("; ") })}
      </p>
    </div>
  );
}

/** S31: push the same export to a GitHub repository as one commit (a new branch is ready for a pull request). */
function GitHubPush({ wfId, version, target }: { wfId: string; version: string; target: string }) {
  const t = useT();
  const [repo, setRepo] = useState("");
  const [branch, setBranch] = useState("agentcanvas/export");
  const [folder, setFolder] = useState("");
  const push = useMutation({
    mutationFn: () => apiFetch<GitHubPushOut>(`/workflows/${wfId}/github`, {
      method: "POST", json: { repo: repo.trim(), branch: branch.trim(), folder: folder.trim(), target, version: version || null },
    }),
  });
  return (
    <details className="github-push small" data-testid="github-push">
      <summary>{t("export.github.title")}</summary>
      <p className="muted">
        {rich("export.github.intro", { secret: <code>GITHUB_TOKEN</code> /* i18n-ignore: a secret's name */ })}
      </p>
      <form className="stack" onSubmit={(e) => { e.preventDefault(); push.mutate(); }}>
        <label htmlFor="gh-repo">{t("export.github.repo")}</label>
        {/* i18n-ignore: how GitHub writes a repository */}
        <input id="gh-repo" placeholder="owner/name" value={repo} onChange={(e) => setRepo(e.target.value)} required />
        <label htmlFor="gh-branch">{t("export.github.branch")}</label>
        <input id="gh-branch" value={branch} onChange={(e) => setBranch(e.target.value)} required />
        <label htmlFor="gh-folder">{t("export.github.folder")}</label>
        {/* i18n-ignore: an example path */}
        <input id="gh-folder" placeholder="agents/support" value={folder} onChange={(e) => setFolder(e.target.value)} />
        <button type="submit" className="primary" data-testid="github-push-button" disabled={push.isPending || !repo.trim()}>
          {push.isPending ? t("export.github.pushing") : t("export.github.push")}</button>
      </form>
      {push.error && <p className="error-text" role="alert">{(push.error as Error).message}</p>}
      {push.data && (
        <p data-testid="github-pushed">
          {rich("export.github.pushed", {
            n: push.data.files, branch: <a href={push.data.url} target="_blank" rel="noreferrer">{push.data.branch}</a>,
            created: push.data.created_branch ? "yes" : "no",
          })}
        </p>
      )}
    </details>
  );
}
