/** The run queue (OPS-4): Settings › Organisation › General › Run queue shows each project's runs going and waiting,
 * and Settings › Project › General › Runs at once sets the project's own limit (project and organisation admins). */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { apiFetch } from "../api/client";
import type { RunLimit, RunQueueOut } from "../api/generated";
import { PROJECT_ID, PROJECT_NAME } from "../api/queries";
import { useCanOrg } from "../api/session";
import { toast } from "../ui/dialog";

/** A typed limit as the API takes it: empty (or 0) is no limit of its own. */
export function runLimitOf(text: string): number | null {
  const n = Number(text);
  return text.trim() === "" || !Number.isInteger(n) || n <= 0 ? null : n;
}

const waited = (s: number | null | undefined) =>
  s == null ? "–" : s < 90 ? `${Math.round(s)} s` : s < 5400 ? `${Math.round(s / 60)} min` : `${(s / 3600).toFixed(1)} h`;

export function OrgRunQueue() {
  const q = useQuery({
    queryKey: ["org-queue"], queryFn: () => apiFetch<RunQueueOut>("/org/queue"), refetchInterval: 10_000,
  });
  const d = q.data;
  return (
    <section className="settings-card" aria-label="Run queue">
      <h2>Run queue</h2>
      <p className="muted small">
        Runs past a runs-at-once limit (the organisation's, a project's or a deployment's) wait here. Free slots go round
        the projects, oldest first in each, so one busy project does not keep the others waiting.
      </p>
      {q.error && <p className="error-text small" role="alert">{(q.error as Error).message}</p>}
      {d && (
        <>
          <p className="small" data-testid="queue-summary">
            {d.running} going, {d.waiting} waiting{d.oldest_wait_s != null ? `, the longest for ${waited(d.oldest_wait_s)}` : ""}
            {d.limit ? ` (the organisation runs ${d.limit} at once)` : " (no organisation limit)"}
          </p>
          {d.projects.length > 0 && (
            <table className="table">
              <thead><tr><th>Project</th><th>Going</th><th>Waiting</th><th>Longest wait</th><th>Its own limit</th></tr></thead>
              <tbody>
                {d.projects.map((p) => (
                  <tr key={p.project_id}>
                    <td>{p.name}</td><td>{p.running}</td><td>{p.waiting}</td><td>{waited(p.oldest_wait_s)}</td>
                    <td>{p.max_concurrent_runs ? `${p.max_concurrent_runs} at once` : "none"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </>
      )}
    </section>
  );
}

export function ProjectRunLimit() {
  const qc = useQueryClient();
  const admin = useCanOrg("admin");
  const key = ["project-run-limit", PROJECT_ID];
  const q = useQuery({ queryKey: key, queryFn: () => apiFetch<RunLimit>(`/projects/${PROJECT_ID}/run-limit`) });
  const [draft, setDraft] = useState("");
  useEffect(() => { if (q.data) setDraft(String(q.data.max_concurrent_runs ?? "")); }, [q.data]);
  const save = useMutation({
    mutationFn: () => apiFetch<RunLimit>(`/projects/${PROJECT_ID}/run-limit`, {
      method: "PUT", json: { max_concurrent_runs: runLimitOf(draft) },
    }),
    onSuccess: (out) => { qc.setQueryData(key, out); toast(`Saved how many runs ${PROJECT_NAME} runs at once`); },
  });
  return (
    <section className="settings-card" aria-label="The project's runs at once">
      <h2>Runs at once</h2>
      <p className="muted small">
        The most of this project's runs that go at once; more wait in the run queue, and other projects' runs go by.
        Empty: no limit of its own (the organisation's still holds). Never above the organisation's.
      </p>
      {q.data && (
        <form className="row gap" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
          <input type="number" min="1" step="1" aria-label="Runs at once" placeholder="no limit" value={draft}
            disabled={!admin} style={{ width: 130 }} onChange={(e) => setDraft(e.target.value)} />
          {admin && <button type="submit" className="primary" disabled={save.isPending}>Save</button>}
        </form>
      )}
      {(q.error ?? save.error) && <p className="error-text small" role="alert">{((q.error ?? save.error) as Error).message}</p>}
    </section>
  );
}
