/** Above ▶ Run: the models this run will use and whether each answers now, so a missing key or a stopped local
 * server shows before the run rather than as its error. A block that follows the project's model is the project's
 * model (Settings › Models), whatever copy it was saved with. */
import { useModelHealth, useSetup } from "../api/queries";
import type { WF } from "../ir/model";
import { ModelStatus } from "../ui/ModelStatus";

export interface RunModel { model: string; project: boolean }

/** The distinct models of the workflow's model blocks, the project's first. Pure. */
export function runModels(wf: WF, projectModel: string | null): RunModel[] {
  const out = new Map<string, RunModel>();
  for (const r of wf.resources) {
    if (r.type !== "model.chat") continue;
    const config = (r.config ?? {}) as { model?: unknown; use_project_model?: unknown };
    const follows = Boolean(config.use_project_model) && projectModel !== null;
    const model = follows ? projectModel : typeof config.model === "string" ? config.model : "";
    if (!model.includes(":")) continue;
    const key = follows ? "project" : model;
    if (!out.has(key)) out.set(key, { model, project: follows });
  }
  return [...out.values()].sort((a, b) => Number(b.project) - Number(a.project));
}

const MAX = 3;

export function RunModels({ wf }: { wf: WF }) {
  const project = useSetup().data?.default_model?.model ?? null;
  const models = runModels(wf, project);
  if (!models.length) return null;
  return (
    <ul className="run-models small" data-testid="run-models" aria-label="models this run uses">
      {models.slice(0, MAX).map((m) => <ModelLine key={m.project ? "project" : m.model} m={m} />)}
      {models.length > MAX && <li className="muted">and {models.length - MAX} more</li>}
    </ul>
  );
}

function ModelLine({ m }: { m: RunModel }) {
  const health = useModelHealth(m.project ? null : m.model);
  return (
    <li data-testid="run-model">
      <code>{m.model}</code>{m.project && <span className="muted"> (the project's model)</span>} <ModelStatus health={health.data} />
    </li>
  );
}
