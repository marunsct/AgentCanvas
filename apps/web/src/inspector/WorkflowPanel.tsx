/** Workflow-level settings shown when nothing is selected. */
import { useQuery } from "@tanstack/react-query";
import { apiFetch } from "../api/client";
import type { SpendOut } from "../api/types";
import { useEditor } from "../editor/store";
import { FrameworkPicker } from "../editor/Frameworks";
import { MAX_ALERTS, parseAlertShares } from "./budget";
import { PolicyFields } from "./PoliciesEditor";
import { type NumberRule, NumberSetting, SettingInput } from "./SettingInput";
import { StateDesigner } from "./StateDesigner";

export function WorkflowPanel() {
  const wf = useEditor((s) => s.wf);
  const dispatch = useEditor((s) => s.dispatch);
  if (!wf) return null;
  const s = wf.settings;
  return (
    <div className="panel-body">
      <h3>Workflow</h3>
      <label>
        Name
        <input defaultValue={wf.name} key={`name-${wf.name}`}
          onBlur={(e) => e.target.value.trim() && e.target.value !== wf.name && dispatch([{ op: "UpdateMeta", name: e.target.value.trim() }])} />
      </label>
      <label>
        Description
        <textarea defaultValue={wf.description} rows={2} key={`desc-${wf.description}`}
          onBlur={(e) => e.target.value !== wf.description && dispatch([{ op: "UpdateMeta", description: e.target.value }])} />
      </label>
      <FrameworkPicker />
      <div className="row gap">
        <NumberSetting label="Recursion limit" value={s.recursion_limit ?? 50} rule={{ min: 1, max: 10_000, whole: true }} required
          onNumber={(n) => dispatch([{ op: "UpdateSettings", patch: { recursion_limit: n } }], { debounceMs: 400 })} />
        <label>
          Durability
          <select value={s.durability ?? "async"} onChange={(e) => dispatch([{ op: "UpdateSettings", patch: { durability: e.target.value } }])}>
            <option value="exit">exit (fastest)</option>
            <option value="async">async (default)</option>
            <option value="sync">sync (side effects)</option>
          </select>
        </label>
      </div>
      <NodeDefaultsEditor />
      <TraceRedactEditor />
      <BudgetEditor />
      <StateDesigner />
    </div>
  );
}

/** `node_defaults`: retries, timeout and cache every block has unless it sets its own (LangGraph's `set_node_defaults`). */
function NodeDefaultsEditor() {
  const defaults = useEditor((s) => s.wf?.settings.node_defaults);
  const dispatch = useEditor((s) => s.dispatch);
  return (
    <details className="budget" open={Boolean(defaults && Object.values(defaults).some((v) => v != null))}>
      <summary>Defaults for every block</summary>
      <p className="small muted">What a block does when it has no setting of its own under Runtime policies. Only LangChain flows apply them.</p>
      <PolicyFields p={defaults ?? {}}
        update={(patch) => dispatch([{ op: "UpdateSettings", patch: { node_defaults: patch } }], { debounceMs: 400 })} />
    </details>
  );
}

const listText = (v: string[] | null | undefined) => (v ?? []).join(", ");
const textList = (raw: string) => raw.split(",").map((x) => x.trim()).filter(Boolean);

/** `trace_redact`: field names whose values never reach a trace, wherever they appear in a step's input or output. */
function TraceRedactEditor() {
  const fields = useEditor((s) => s.wf?.settings.trace_redact);
  const dispatch = useEditor((s) => s.dispatch);
  return (
    <label>
      Hide these fields from traces
      <SettingInput placeholder="e.g. email, card_number" aria-label="trace redact fields"
        title="Comma-separated field names. Their values are replaced by [redacted] in every trace of this workflow."
        value={fields ?? []} toText={listText} fromText={textList}
        onText={(raw) => dispatch([{ op: "UpdateSettings", patch: { trace_redact: textList(raw) } }], { debounceMs: 400 })} />
    </label>
  );
}

const TOKENS = { min: 1, whole: true };
const MORE_THAN_0 = { min: 0, above: true };
const BUDGET_FIELDS: [key: string, label: string, step: number, rule: NumberRule][] = [
  ["max_tokens", "Tokens per run", 1, TOKENS],
  ["max_cost_usd", "USD per run", 0.01, MORE_THAN_0],
  ["max_seconds", "Seconds per run", 1, MORE_THAN_0],
  ["thread_max_tokens", "Tokens per conversation", 1, TOKENS],
  ["thread_max_cost_usd", "USD per conversation", 0.01, MORE_THAN_0],
  ["daily_max_cost_usd", "USD per day (all runs)", 0.01, MORE_THAN_0],
  ["monthly_max_cost_usd", "USD per month (all runs)", 0.01, MORE_THAN_0],
];

const sharesText = (v: number[] | null | undefined) => (v ? v.map((x) => Math.round(x * 100)).join(", ") : "");

/** Budgets (FR-X-15): the runner stops a run that goes over; empty = no limit. */
function BudgetEditor() {
  const budget = useEditor((s) => s.wf?.settings.budget) as Record<string, number | null | undefined> | null | undefined;
  const alertAt = (budget as { alert_at?: number[] | null } | null | undefined)?.alert_at;
  const dispatch = useEditor((s) => s.dispatch);
  return (
    <details className="budget" open={Boolean(budget && Object.values(budget).some((v) => v != null))}>
      <summary>Budget</summary>
      <div className="budget-grid">
        {BUDGET_FIELDS.map(([key, label, step, rule]) => (
          <NumberSetting key={key} label={label} name={`budget ${label}`} step={step} rule={rule} placeholder="no limit" value={budget?.[key]}
            onNumber={(n) => dispatch([{ op: "UpdateSettings", patch: { budget: { [key]: n } } }], { debounceMs: 400 })} />
        ))}
        <label>
          Alert at (% of day or month, up to {MAX_ALERTS})
          <SettingInput placeholder="80" aria-label="budget alert at percent" title={`Up to ${MAX_ALERTS} percents, e.g. 50, 80`}
            value={alertAt ?? null} toText={sharesText} fromText={parseAlertShares}
            onText={(raw) => {
              const shares = parseAlertShares(raw);
              if (shares !== undefined) dispatch([{ op: "UpdateSettings", patch: { budget: { alert_at: shares } } }], { debounceMs: 400 });
            }} />
        </label>
      </div>
      <Spending />
    </details>
  );
}

const usd = (v: number) => `$${v < 0.01 && v > 0 ? v.toPrecision(2) : v.toFixed(2)}`;

/** S26: what the workflow's runs spent today and this month, against its day and month budgets, and its cost alerts. */
function Spending() {
  const workflowId = useEditor((s) => s.workflowId);
  const { data, refetch, isFetching } = useQuery({
    queryKey: ["spend", workflowId],
    queryFn: () => apiFetch<SpendOut>(`/workflows/${workflowId}/spend`),
    enabled: Boolean(workflowId),
  });
  if (!data) return null;
  const line = (p: SpendOut["day"], name: string) => {
    const share = p.limit_usd ? ` of ${usd(p.limit_usd)} (${Math.round((p.spent_usd / p.limit_usd) * 100)}%)` : "";
    const extras = [
      `${p.runs} run${p.runs === 1 ? "" : "s"}`,
      p.cache_hits ? `${p.cache_hits} cached answer${p.cache_hits === 1 ? "" : "s"}` : "",
      p.fallbacks ? `${p.fallbacks} answered by a backup model` : "",
    ].filter(Boolean).join(" · ");
    return <li data-testid={`spend-${p.period}`}><strong>{name}</strong> {usd(p.spent_usd)}{share} · {extras}</li>;
  };
  return (
    <div className="spending" aria-label="spending">
      <div className="row gap">
        <span className="small muted">Spending (UTC)</span>
        <button type="button" className="small" disabled={isFetching} onClick={() => void refetch()}>Refresh</button>
      </div>
      <ul className="small">{line(data.day, "Today")}{line(data.month, "This month")}</ul>
      {data.alerts.length > 0 && (
        <ul className="small cost-alerts" aria-label="cost alerts">
          {data.alerts.slice(0, 5).map((a) => (
            <li key={a.id} className={a.share >= 1 ? "error" : "warning"}>{a.message} · {new Date(a.created_at).toLocaleString()}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
