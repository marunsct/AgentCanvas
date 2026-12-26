/** Which workflow a guided build runs on. */
import { apiFetch } from "../api/client";
import type { WorkflowOut } from "../api/generated";
import { PROJECT_ID } from "../api/queries";
import type { WF } from "../ir/model";
import { built } from "./steps";
import { resumeTarget, TOUR_NAME, tourFor } from "./Tutor";

/** The guided build under way, or the unfinished workflow an earlier one made: never another "My first workflow" per
 * click. One that has every step built already is left alone (it would start at "Run it" again, with everything there):
 * a guided build started again gets a fresh one. */
export async function guidedWorkflow(workflows: { id: string; name: string }[]): Promise<string> {
  const id = resumeTarget(workflows);
  if (id && (id === tourFor() || !built((await apiFetch<WorkflowOut>(`/workflows/${id}`)).ir as unknown as WF))) return id;
  return (await apiFetch<{ id: string }>(`/projects/${PROJECT_ID}/workflows`, { method: "POST", json: { name: TOUR_NAME } })).id;
}
