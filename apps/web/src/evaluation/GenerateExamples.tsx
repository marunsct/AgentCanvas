/** Generate examples (AIQ-08c): a model writes new examples for a dataset from the workflow's description, one of the
 * project's knowledge bases, the dataset's own examples or past runs. They come back marked "pending review":
 * experiments and release gates leave them out until someone approves them in the examples table. */
import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { apiFetch } from "../api/client";
import type { GeneratedOut, KnowledgeBaseOut } from "../api/generated";
import { errorText } from "../ui/QueryStatus";
import { useSubmitOnce } from "../ui/useSubmitOnce";

export type Source = "description" | "knowledge" | "examples" | "runs";
export const MAX_GENERATE = 50; // the API's limit a request

export interface GenerateDraft {
  source: Source;
  count: string;
  model: string;
  kb: string;
  instructions: string;
  references: boolean;
}

export const NEW_GENERATE: GenerateDraft = {
  source: "description", count: "10", model: "", kb: "", instructions: "", references: true,
};

const SOURCES: Record<Source, string> = {
  description: "the workflow's description",
  knowledge: "a knowledge base",
  examples: "this dataset's examples",
  runs: "recent production runs (personal data redacted)",
};

/** The request body: the count kept within 1–50, empty fields left out. */
export function generateBody(d: GenerateDraft): Record<string, unknown> {
  const n = Math.trunc(Number(d.count));
  const body: Record<string, unknown> = {
    source: d.source, count: Number.isFinite(n) && n > 0 ? Math.min(n, MAX_GENERATE) : 10, references: d.references,
  };
  if (d.model.trim()) body.model = d.model.trim();
  if (d.instructions.trim()) body.instructions = d.instructions.trim();
  if (d.source === "knowledge" && d.kb) body.knowledge_base_id = d.kb;
  return body;
}

/** One line on what a generation did: "Added 8 of 10 · 2 unusable · 2 calls · $0.0031". */
export function reportLine(r: GeneratedOut["generation"]): string {
  const parts = [`Added ${r.added} of ${r.requested}`];
  if (r.dropped) parts.push(`${r.dropped} unusable`);
  parts.push(`${r.calls} call${r.calls === 1 ? "" : "s"}`);
  if (r.cost_usd) parts.push(`$${r.cost_usd.toFixed(4)}`);
  return parts.join(" · ") + (r.stopped ? ` — ${r.stopped}` : "");
}

export function GenerateExamples({ dsId, workflowId, onDone }: { dsId: string; workflowId: string; onDone: () => void }) {
  const [d, setD] = useState<GenerateDraft>(NEW_GENERATE);
  const [done, setDone] = useState<string | null>(null);
  const wf = useQuery({
    queryKey: ["workflow-project", workflowId],
    queryFn: () => apiFetch<{ project_id: string }>(`/workflows/${workflowId}`),
    enabled: d.source === "knowledge",
  });
  const pid = wf.data?.project_id;
  const kbs = useQuery({
    queryKey: ["knowledge", pid],
    queryFn: () => apiFetch<KnowledgeBaseOut[]>(`/projects/${pid}/knowledge`),
    enabled: d.source === "knowledge" && !!pid,
  });
  const run = useMutation({
    mutationFn: () => apiFetch<GeneratedOut>(`/datasets/${dsId}/generate`, { method: "POST", json: generateBody(d) }),
    onSuccess: (out) => { setDone(reportLine(out.generation)); onDone(); },
  });
  const once = useSubmitOnce(() => { setDone(null); return run.mutateAsync(); });
  const set = (patch: Partial<GenerateDraft>) => setD({ ...d, ...patch });
  return (
    <details className="generate-examples" data-testid="generate-examples">
      <summary className="small">Generate examples with a model</summary>
      <form className="stack small" {...once}>
        <p className="muted">
          A model writes new examples. They are marked <i>pending review</i>: experiments and release gates leave them out
          until you approve them. The model's calls count against the spending caps.
        </p>
        <label>From{" "}
          <select aria-label="generate from" value={d.source} onChange={(e) => set({ source: e.target.value as Source })}>
            {(Object.keys(SOURCES) as Source[]).map((s) => <option key={s} value={s}>{SOURCES[s]}</option>)}
          </select>
        </label>
        {d.source === "knowledge" && (
          <label>Knowledge base{" "}
            <select aria-label="knowledge base" required value={d.kb} onChange={(e) => set({ kb: e.target.value })}>
              <option value="">Choose…</option>
              {kbs.data?.map((kb) => <option key={kb.id} value={kb.id}>{kb.name}</option>)}
            </select>
          </label>
        )}
        <label>How many{" "}
          <input type="number" min={1} max={MAX_GENERATE} aria-label="how many examples" value={d.count}
            onChange={(e) => set({ count: e.target.value })} />
        </label>
        <label>Model{" "}
          <input placeholder="default: the project's model for AI judges" aria-label="generation model" value={d.model}
            onChange={(e) => set({ model: e.target.value })} />
        </label>
        <label>Instructions{" "}
          <textarea rows={2} maxLength={2000} aria-label="generation instructions" placeholder="What to cover: edge cases, languages, tricky requests…"
            value={d.instructions} onChange={(e) => set({ instructions: e.target.value })} />
        </label>
        <label className="row"><input type="checkbox" checked={d.references} onChange={(e) => set({ references: e.target.checked })} /> Write reference outputs too</label>
        <div className="row gap">
          <button type="submit" disabled={run.isPending}>{run.isPending ? "Writing…" : "Generate"}</button>
          {done && <span className="muted" data-testid="generate-report">{done}</span>}
          {run.error && <span role="alert" className="error-text">{errorText(run.error)}</span>}
        </div>
      </form>
    </details>
  );
}
