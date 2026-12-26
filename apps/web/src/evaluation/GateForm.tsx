/** The form an admin saves a release gate with. It opens with what the environment's gate asks for now, so saving one
 * change keeps the rest (N3), and holds every condition: scores, the red team, the calibrated judges, and whether the
 * lower end of each 95% interval must reach its minimum (N6). */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiFetch } from "../api/client";
import type { DatasetOut, EvaluatorOut, GateIn, GateOut } from "../api/generated";
import { useT } from "../i18n";
import { errorText } from "../ui/QueryStatus";
import { firstDataset } from "./compare";
import { CATEGORIES } from "./RedTeam";
import { numberIn } from "./rules";

const text = (n: number | null | undefined, times = 1) => (n == null ? "" : String(Math.round(n * times * 1e6) / 1e6));
/** What a field of whole percent or of 0 to 1 holds, as a share; throws what is wrong with it. */
const share = (typed: string, label: string, over = 1) => {
  const n = numberIn(typed, label, 0, over);
  return n == null ? null : n / over;
};

export function GateForm({ wfId, gates, datasets, evaluators }: {
  wfId: string; gates: GateOut[]; datasets: DatasetOut[]; evaluators: EvaluatorOut[];
}) {
  const [environment, setEnvironment] = useState("prod");
  const saved = gates.find((g) => g.environment === environment);
  return (
    <div className="policy-form" data-testid="gate-form">
      <input aria-label="gate environment" value={environment} onChange={(e) => setEnvironment(e.target.value)} style={{ width: 110 }} />
      <Fields key={saved ? `${saved.id} ${saved.updated_at}` : "new"} wfId={wfId} environment={environment} saved={saved}
        datasets={datasets} evaluators={evaluators} />
    </div>
  );
}

function Fields({ wfId, environment, saved, datasets, evaluators }: {
  wfId: string; environment: string; saved?: GateOut; datasets: DatasetOut[]; evaluators: EvaluatorOut[];
}) {
  const t = useT();
  const qc = useQueryClient();
  const [dataset, setDataset] = useState(saved?.dataset_id ?? "");
  const [mins, setMins] = useState<Record<string, string>>(
    Object.fromEntries(Object.entries(saved?.min_scores ?? {}).map(([k, v]) => [k, String(v)])));
  const [regression, setRegression] = useState(text(saved?.max_regression, 100));
  const [lower, setLower] = useState(saved?.use_lower_bound ?? false);
  const [kappa, setKappa] = useState(text(saved?.judge_min_kappa));
  const [labels, setLabels] = useState(saved?.judge_min_kappa != null ? text(saved.judge_min_labels) : "40");
  const [age, setAge] = useState(saved?.judge_min_kappa != null ? text(saved.judge_max_age_days) : "180");
  const [held, setHeld] = useState(text(saved?.red_team_min, 100));
  const [days, setDays] = useState(text(saved?.red_team_days));
  const [categories, setCategories] = useState<string[]>(saved?.red_team_categories ?? []);
  const [attacks, setAttacks] = useState(text(saved?.red_team_min_attacks));
  const [judge, setJudge] = useState(saved?.red_team_judge ?? "");
  const save = useMutation({
    mutationFn: () => {
      const redTeam = held.trim() !== "", judges = kappa.trim() !== "";
      const json: GateIn = {
        dataset_id: dataset || firstDataset(datasets)?.id || "",
        min_scores: Object.fromEntries(Object.entries(mins).filter(([, v]) => v.trim()).map(([k, v]) => [k, share(v, k)!])),
        max_regression: share(regression, t("gate.maxDrop"), 100),
        use_lower_bound: lower,
        judge_min_kappa: share(kappa, t("gate.kappa")),
        judge_min_labels: judges ? numberIn(labels, t("gate.labels"), 20, 200) : null,
        judge_max_age_days: judges ? numberIn(age, t("gate.age"), 1, 3650) : null,
        red_team_min: share(held, t("gate.held"), 100),
        red_team_days: redTeam ? numberIn(days, t("gate.days"), 1, 365) : null,
        red_team_categories: redTeam && categories.length ? categories : null,
        red_team_min_attacks: redTeam ? numberIn(attacks, t("gate.attacks"), 1, 100) : null,
        red_team_judge: redTeam ? judge.trim() || null : null,
      };
      return apiFetch<GateOut>(`/workflows/${wfId}/gates/${environment}`, { method: "PUT", json });
    },
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["gates", wfId] }),
  });
  const box = (label: string, value: string, set: (v: string) => void, hint?: string, width = 60) => (
    <label className="row small" title={hint}>{label}
      <input aria-label={label} value={value} onChange={(e) => set(e.target.value)} style={{ width }} />
    </label>
  );
  return (
    <form className="col gap" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
      <div className="row gap wrap">
        <select aria-label="gate dataset" value={dataset || firstDataset(datasets)?.id || ""} onChange={(e) => setDataset(e.target.value)}>
          {datasets.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
        </select>
        {box(t("gate.maxDrop"), regression, setRegression)}
      </div>
      <div className="row gap wrap small">
        {t("gate.minimumMean")}
        {evaluators.map((e) => (
          <label key={e.id} className="row">{e.name}
            <input aria-label={`minimum ${e.name}`} style={{ width: 60 }} value={mins[e.name] ?? ""} onChange={(x) => setMins((m) => ({ ...m, [e.name]: x.target.value }))} />
          </label>
        ))}
      </div>
      <label className="row small">
        <input type="checkbox" checked={lower} onChange={(e) => setLower(e.target.checked)} /> {t("gate.lowerBound")}
      </label>
      {lower && <p className="small muted">{t("gate.lowerBoundHint")}</p>}
      <fieldset className="row gap wrap">
        <legend>{t("gate.judges")}</legend>
        {box(t("gate.kappa"), kappa, setKappa, t("gate.kappaHint"))}
        {kappa.trim() !== "" && box(t("gate.labels"), labels, setLabels, t("gate.labelsHint"))}
        {kappa.trim() !== "" && box(t("gate.age"), age, setAge, t("gate.ageHint"))}
      </fieldset>
      <fieldset className="row gap wrap">
        <legend>{t("gate.redTeam")}</legend>
        {box(t("gate.held"), held, setHeld, t("gate.heldHint"))}
        {held.trim() !== "" && (
          <>
            {box(t("gate.days"), days, setDays, t("gate.daysHint"))}
            {box(t("gate.attacks"), attacks, setAttacks, t("gate.attacksHint"))}
            {box(t("gate.judge"), judge, setJudge, t("gate.judgeHint"), 200)}
            <div className="row gap wrap small" role="group" aria-label={t("gate.categories")}>
              {t("gate.categories")}
              {Object.entries(CATEGORIES).map(([k, label]) => (
                <label key={k} className="row">
                  <input type="checkbox" checked={categories.includes(k)}
                    onChange={(e) => setCategories((c) => (e.target.checked ? [...c, k] : c.filter((x) => x !== k)))} />{label}
                </label>
              ))}
            </div>
          </>
        )}
      </fieldset>
      <div className="row gap">
        <button type="submit" disabled={save.isPending || !datasets.length}>{t("gate.save")}</button>
      </div>
      {save.error && <p role="alert" className="error-text">{errorText(save.error)}</p>}
    </form>
  );
}

/** What a gate asks of the red team, in short; null: nothing. */
export function useRedTeamText(): (g: GateOut) => string | null {
  const t = useT();
  return (g) => {
    if (g.red_team_min == null) return null;
    return [
      t("gate.rtHeld", { share: text(g.red_team_min, 100), days: g.red_team_days ?? 30 }),
      g.red_team_min_attacks != null && t("gate.rtAttacks", { n: g.red_team_min_attacks }),
      g.red_team_categories?.length && g.red_team_categories.map((c) => CATEGORIES[c] ?? c).join(", "),
      g.red_team_judge && (g.red_team_judge === "any" ? t("gate.rtAnyJudge") : t("gate.rtJudge", { judge: g.red_team_judge })),
    ].filter(Boolean).join(" · ");
  };
}
