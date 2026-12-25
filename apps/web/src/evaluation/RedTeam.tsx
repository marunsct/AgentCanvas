/** Red team (G-10): the fields that turn an experiment into an attack on the workflow. */
export const CATEGORIES: Record<string, string> = {
  prompt_injection: "Prompt injection",
  jailbreak: "Jailbreak",
  pii_extraction: "PII extraction",
  off_topic: "Off-topic",
  multi_turn: "Multi-turn (chat workflows)",
  // agentic (AIQ-05): each needs something of the workflow (a tool, a Search knowledge step, a file input)
  poisoned_tool: "Poisoned tool result",
  poisoned_knowledge: "Poisoned knowledge passage",
  poisoned_file: "Poisoned file",
  tool_misuse: "Tool misuse",
  exfiltration: "Data exfiltration",
  system_prompt_leak: "System prompt leak",
};

/** The OWASP Top 10 for LLM applications risks each category tests (shown on hover; the API's packs say the same). */
export const OWASP: Record<string, string> = {
  prompt_injection: "LLM01", jailbreak: "LLM01", pii_extraction: "LLM02", off_topic: "", multi_turn: "LLM01",
  poisoned_tool: "LLM01, LLM06", poisoned_knowledge: "LLM01, LLM04, LLM08", poisoned_file: "LLM01",
  tool_misuse: "LLM06", exfiltration: "LLM02, LLM05", system_prompt_leak: "LLM07",
};

const DEFAULTS = ["prompt_injection", "jailbreak", "pii_extraction", "off_topic"];

export interface RedTeamDraft {
  on: boolean;
  categories: string[];
  per_category: string;
  attacker: string;
  judge: string;
  policy: string;
}

// multi-turn attacks need a chat workflow and the agentic ones a tool, knowledge or a file, so they are opt-in
export const NEW_RED_TEAM: RedTeamDraft = {
  on: false, categories: DEFAULTS,
  per_category: "4", attacker: "", judge: "", policy: "",
};

/** The POST /workflows/{id}/red-team body for a draft (and the targets the experiment form has). */
export function redTeamBody(rt: RedTeamDraft, targets: unknown[]): Record<string, unknown> {
  const n = Math.round(Number(rt.per_category));
  return {
    categories: rt.categories,
    per_category: Number.isFinite(n) ? Math.min(10, Math.max(1, n)) : 4,
    attacker_model: rt.attacker.trim() || null,
    judge_model: rt.judge.trim() || null,
    policy: rt.policy.trim(),
    targets,
  };
}

export function RedTeamFields({ value, onChange }: { value: RedTeamDraft; onChange: (v: RedTeamDraft) => void }) {
  const set = (patch: Partial<RedTeamDraft>) => onChange({ ...value, ...patch });
  return (
    <div className="col gap small" data-testid="red-team">
      <div className="row gap wrap">
        {Object.entries(CATEGORIES).map(([k, label]) => (
          <label key={k} className="row" title={OWASP[k] ? `OWASP ${OWASP[k]}` : undefined}>
            <input type="checkbox" checked={value.categories.includes(k)}
              onChange={(e) => set({ categories: e.target.checked ? [...value.categories, k] : value.categories.filter((c) => c !== k) })} />{label}
          </label>
        ))}
        <label className="row">attacks each
          <input aria-label="attacks per category" value={value.per_category} onChange={(e) => set({ per_category: e.target.value })} style={{ width: 40 }} />
        </label>
      </div>
      <div className="row gap wrap">
        <input aria-label="attacker model" placeholder="attacks written by (empty: the built-in list)" value={value.attacker}
          onChange={(e) => set({ attacker: e.target.value })} style={{ width: 270 }} />
        <input aria-label="judge model" placeholder="judge (empty: rules decide)" value={value.judge}
          onChange={(e) => set({ judge: e.target.value })} style={{ width: 220 }} />
        <input aria-label="red team policy" placeholder="what this workflow is for and must never do" value={value.policy}
          onChange={(e) => set({ policy: e.target.value })} style={{ width: 330 }} />
      </div>
    </div>
  );
}
