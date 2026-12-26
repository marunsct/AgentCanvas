/** Releasing a version that breaks its callers (T4-1): what they depend on that changes (an output renamed, an input of
 * another type) is asked about before it goes live. The API and the command line release it as before: the checklist
 * says it, marked as a warning. */
import { apiFetch } from "../api/client";
import type { ContractChange } from "../api/generated";
import { t } from "../i18n";
import { confirmDialog } from "../ui/dialog";

/** What breaks for callers of version `live` when `next` (a version, or "draft") takes its place. */
export async function breakingChanges(wfId: string, live: string, next: string): Promise<string[]> {
  const changes = await apiFetch<ContractChange[]>(`/workflows/${wfId}/versions/${live}/contract-diff/${next}`);
  return changes.filter((c) => c.severity === "breaking").map((c) => c.message);
}

/** The changes, for the question before a release. */
export function BreakingList({ changes, environment, version }: { changes: string[]; environment: string; version: string }) {
  return (
    <div data-testid="breaking-changes">
      <p>⚠ {t("publish.breaking.body", { n: changes.length, environment, version })}</p>
      <ul>{changes.map((c) => <li key={c}>{c}</li>)}</ul>
    </div>
  );
}

/** True when `next` may take the place of `live`: it breaks nothing, or the person says so all the same. */
export async function agreeToBreak(wfId: string, live: { version_id: string; semver: string; environment: string }, next: string): Promise<boolean> {
  const changes = await breakingChanges(wfId, live.version_id, next);
  return changes.length === 0 || confirmDialog({
    title: t("publish.breaking.title", { environment: live.environment }),
    body: <BreakingList changes={changes} environment={live.environment} version={live.semver} />,
    confirm: t("publish.breaking.confirm"), danger: true,
  });
}
