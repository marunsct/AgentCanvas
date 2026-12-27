/** Settings › Project › General › The project as files: download the project's manifest (a zip), and import one, into
 * this project or as a new one. What an import would change is shown first (the API's plan), and only that is done:
 * when the project changed meanwhile, the server refuses and the new plan is shown. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useId, useState } from "react";
import { ApiError, apiDownload, apiFetch } from "../api/client";
import type { ManifestApplyOut, ManifestImportOut, ManifestImportPlanOut, ManifestItemOut, ManifestPlanOut } from "../api/generated";
import { PROJECT_ID, PROJECT_NAME, switchProject } from "../api/queries";
import { useCan, useCanOrg } from "../api/session";
import { msg, useT } from "../i18n";
import { confirmDialog, toast } from "../ui/dialog";

/** The server takes 20 MB a request, and a zip travels as base64 (a third larger). */
export const MAX_ZIP_BYTES = 14 * 1024 * 1024;

const KINDS: Record<string, string> = {
  variable: msg("settings.files.kind.variable"), secret: msg("settings.files.kind.secret"),
  connection: msg("settings.files.kind.connection"), prompt: msg("settings.files.kind.prompt"),
  library: msg("settings.files.kind.library"), knowledge_base: msg("settings.files.kind.knowledge_base"),
  knowledge_source: msg("settings.files.kind.knowledge_source"), workflow: msg("settings.files.kind.workflow"),
  code: msg("settings.files.kind.code"), evaluator: msg("settings.files.kind.evaluator"),
  dataset: msg("settings.files.kind.dataset"), test_case: msg("settings.files.kind.test_case"),
  trigger: msg("settings.files.kind.trigger"), gate: msg("settings.files.kind.gate"),
  online_evaluator: msg("settings.files.kind.online_evaluator"), deployment: msg("settings.files.kind.deployment"),
  policy: msg("settings.files.kind.policy"), table: msg("settings.files.kind.table"),
  default_model: msg("settings.files.kind.default_model"),
};
const ACTIONS = { create: msg("settings.files.create"), update: msg("settings.files.update"), delete: msg("settings.files.delete") } as const;

type Target = "here" | "new";
interface Chosen { name: string; archive: string }

async function toBase64(file: File): Promise<string> {
  const url = await new Promise<string>((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(r.result as string);
    r.onerror = () => reject(r.error ?? new Error(file.name));
    r.readAsDataURL(file);
  });
  return url.slice(url.indexOf(",") + 1);
}

/** A value of a plan's difference, short enough for a line. */
export function shown(value: unknown): string {
  const text = typeof value === "string" ? value : value === undefined || value === null ? "–" : JSON.stringify(value);
  return text.length > 200 ? `${text.slice(0, 200)}…` : text;
}

export function ProjectFiles() {
  const t = useT();
  const builder = useCan("builder");
  const maker = useCanOrg("builder"); // a new project is the organisation's
  const [file, setFile] = useState<Chosen | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const id = useId();
  const download = useMutation({ mutationFn: () => apiDownload(`/projects/${PROJECT_ID}/manifest`, "project-manifest.zip") });
  const pick = async (f: File) => {
    setProblem(null);
    setFile(null);
    if (f.size > MAX_ZIP_BYTES) { setProblem(t("settings.files.tooLarge", { file: f.name, mb: MAX_ZIP_BYTES / 1024 / 1024 })); return; }
    try { setFile({ name: f.name, archive: await toBase64(f) }); } catch { setProblem(t("settings.files.unreadable", { file: f.name })); }
  };
  return (
    <section className="settings-card" aria-label={t("settings.files.title")} data-testid="project-files">
      <h2>{t("settings.files.title")}</h2>
      <p className="muted small">{t("settings.files.about")}</p>
      <p className="muted small">{t("settings.files.leftOut")}</p>
      <div className="row gap wrap">
        <button type="button" disabled={download.isPending} onClick={() => download.mutate()}>{t("settings.files.download")}</button>
        {(builder || maker) && (
          <>
            <label className="button" htmlFor={id}>{t("settings.files.choose")}</label>
            <input id={id} type="file" accept=".zip,application/zip" className="visually-hidden" data-testid="project-files-input"
              onChange={(e) => { const f = e.target.files?.[0]; if (f) void pick(f); e.target.value = ""; }} />
          </>
        )}
      </div>
      {!builder && !maker && <p className="muted small">{t("settings.files.needsBuilder")}</p>}
      {download.error && <p className="error-text small" role="alert">{(download.error as Error).message}</p>}
      {problem && <p className="error-text small" role="alert">{problem}</p>}
      {file && <ImportFiles key={file.archive} file={file} here={builder} fresh={maker} onClose={() => setFile(null)} />}
    </section>
  );
}

function ImportFiles({ file, here, fresh, onClose }: { file: Chosen; here: boolean; fresh: boolean; onClose: () => void }) {
  const t = useT();
  const qc = useQueryClient();
  const [target, setTarget] = useState<Target>(here ? "here" : "new");
  const [prune, setPrune] = useState(false);
  const [named, setNamed] = useState<string | null>(null);
  const [moved, setMoved] = useState(false);
  const group = useId();
  const plan = useQuery({
    queryKey: ["project-files", PROJECT_ID, target, target === "here" && prune, file.archive],
    queryFn: () => target === "here"
      ? apiFetch<ManifestPlanOut>(`/projects/${PROJECT_ID}/manifest/plan`, { method: "POST", json: { archive: file.archive, prune } })
      : apiFetch<ManifestImportPlanOut>("/projects/import/plan", { method: "POST", json: { archive: file.archive } }),
    retry: false, staleTime: Infinity, gcTime: 0, refetchOnWindowFocus: false,
  });
  const name = named ?? (plan.data as ManifestImportPlanOut | undefined)?.name ?? "";
  const run = useMutation({
    mutationFn: (p: ManifestPlanOut): Promise<ManifestApplyOut | ManifestImportOut> => target === "here"
      ? apiFetch<ManifestApplyOut>(`/projects/${PROJECT_ID}/manifest/apply`, {
          method: "POST", json: { archive: file.archive, prune, plan_hash: p.plan_hash } })
      : apiFetch<ManifestImportOut>("/projects/import", { method: "POST", json: { archive: file.archive, name: name.trim() } }),
    onMutate: () => setMoved(false),
    onSuccess: (done) => toast(t("settings.files.done", { n: done.applied.length })),
    onSettled: () => void qc.invalidateQueries({ predicate: (q) => q.queryKey[0] !== "project-files" }),
    onError: (e) => {
      if (target !== "here") return;
      // the plan is no longer the one shown, or some of it was done before it failed: show what is left now
      setMoved(e instanceof ApiError && e.status === 409 && e.problem.plan_hash !== undefined);
      void plan.refetch();
    },
  });
  const items = plan.data?.items ?? [];
  const todo = items.filter((i) => i.action !== "none" && !i.skipped);
  const left = items.filter((i) => i.action !== "none" && i.skipped);
  const deletes = todo.filter((i) => i.action === "delete").length;
  const start = async () => {
    if (!plan.data) return;
    if (deletes && !(await confirmDialog({ title: t("settings.files.confirmDelete", { n: deletes }), danger: true,
      body: t("settings.files.confirmDeleteBody"), confirm: t("settings.files.import") }))) return;
    run.mutate(plan.data);
  };
  if (run.data) return <Done out={run.data} onClose={onClose} />;
  const choose = (next: Target) => { run.reset(); setMoved(false); setTarget(next); };
  return (
    <div className="diff-box" data-testid="project-files-plan">
      <h3>{t("settings.files.from", { file: file.name })}</h3>
      <div role="radiogroup" aria-label={t("settings.files.where")} className="row gap wrap small">
        {here && <label><input type="radio" name={group} checked={target === "here"} disabled={run.isPending}
          onChange={() => choose("here")} /> {t("settings.files.here", { project: PROJECT_NAME })}</label>}
        {fresh && <label><input type="radio" name={group} checked={target === "new"} disabled={run.isPending}
          onChange={() => choose("new")} /> {t("settings.files.new")}</label>}
      </div>
      {target === "here"
        ? <label className="small"><input type="checkbox" checked={prune} disabled={run.isPending} onChange={(e) => { run.reset(); setPrune(e.target.checked); }} /> {t("settings.files.prune")}</label>
        : <label className="small">{t("settings.files.name")} <input value={name} maxLength={100} disabled={run.isPending} onChange={(e) => setNamed(e.target.value)} /></label>}
      {plan.isFetching && <p className="muted small" role="status">{t("settings.files.reading")}</p>}
      {plan.error && !plan.isFetching && <p className="error-text small" role="alert">{(plan.error as Error).message}</p>}
      {plan.data && !plan.isFetching && !plan.error && (
        <>
          {todo.length > 0
            ? <><h4>{target === "here" ? t("settings.files.willChange", { n: todo.length }) : t("settings.files.willMake", { n: todo.length })}</h4><Items items={todo} /></>
            : <p className="small">{t("settings.files.nothing")}</p>}
          {left.length > 0 && <><h4>{t("settings.files.willLeave", { n: left.length })}</h4><Items items={left} /></>}
          {(plan.data.warnings ?? []).map((w) => <p key={w} className="small muted">{w}</p>)}
        </>
      )}
      {moved && <p className="small" role="alert">{t("settings.files.moved")}</p>}
      {run.error && !moved && <p className="error-text small" role="alert">{(run.error as Error).message}</p>}
      <div className="row gap">
        <button type="button" className="primary" onClick={() => void start()}
          disabled={!plan.data || plan.isFetching || Boolean(plan.error) || run.isPending || (target === "here" ? todo.length === 0 : !name.trim())}>
          {run.isPending ? t("settings.files.importing") : target === "here" ? t("settings.files.import") : t("settings.files.make")}</button>
        <button type="button" disabled={run.isPending} onClick={onClose}>{t("common.cancel")}</button>
      </div>
    </div>
  );
}

/** What was done, and what is left for a person: secrets to set, versions to publish. */
function Done({ out, onClose }: { out: ManifestApplyOut | ManifestImportOut; onClose: () => void }) {
  const t = useT();
  const noted = out.applied.filter((i) => i.note);
  return (
    <div className="diff-box" role="status" data-testid="project-files-done">
      <p>{"project_id" in out ? t("settings.files.made", { project: out.name }) : t("settings.files.done", { n: out.applied.length })}</p>
      {out.skipped.length + noted.length > 0 && <><h4>{t("settings.files.toDo")}</h4><Items items={[...out.skipped, ...noted]} /></>}
      <div className="row gap">
        {"project_id" in out && <button type="button" className="primary" onClick={() => switchProject(out.project_id)}>{t("settings.files.open")}</button>}
        <button type="button" onClick={onClose}>{t("settings.files.close")}</button>
      </div>
    </div>
  );
}

function Items({ items }: { items: ManifestItemOut[] }) {
  const t = useT();
  return (
    <ul className="small">
      {items.map((i) => (
        <li key={`${i.kind} ${i.name}`}>
          <b>{t(ACTIONS[i.action as keyof typeof ACTIONS])}</b> {KINDS[i.kind] ? t(KINDS[i.kind]) : i.kind} <code>{i.name}</code>
          {(i.skipped || i.note) && <span className="muted">{`: ${[i.skipped, i.note].filter(Boolean).join("; ")}`}</span>}
          {(i.diff ?? []).length > 0 && (
            <details>
              <summary>{t("settings.files.changes", { n: (i.diff ?? []).length })}</summary>
              <ul>{(i.diff ?? []).map((d) => <li key={d.path}><code>{d.path}</code>{": "}<del>{shown(d.before)}</del>{" → "}<ins>{shown(d.after)}</ins></li>)}</ul>
            </details>
          )}
        </li>
      ))}
    </ul>
  );
}
