/** Settings › Models: what a change of the project's model reaches (drafts, at their next run) and what it does not
 *  (published versions keep the model they were saved with), with the workflows to publish again. */
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { apiFetch } from "../api/client";
import type { ModelReach as Reach, ModelFollower } from "../api/generated";
import { PROJECT_ID } from "../api/queries";
import { rich, useT } from "../i18n";
import { QueryStatus } from "../ui/QueryStatus";

export function ModelReach() {
  const t = useT();
  const q = useQuery({ queryKey: ["model-reach", PROJECT_ID], queryFn: () => apiFetch<Reach>(`/projects/${PROJECT_ID}/setup/reach`) });
  if (!q.data) return <QueryStatus q={q} what={t("settings.model.reachWhat")} />;
  const { model, drafts, deployments } = q.data;
  const older = deployments.filter((d) => !d.current);
  const following = deployments.filter((d) => d.follows);
  return (
    <div data-testid="model-reach">
      <p className="small muted">{t("settings.model.reach", { n: drafts })}</p>
      {older.length > 0 && <>
        <p className="small warn-text" role="status">{t("settings.model.publishAgain", { model: model ?? "", n: older.length })}</p>
        <ul className="small" data-testid="model-publish-again">
          {older.map((d) => <li key={d.deployment_id}>{rich("settings.model.keeps", { ...names(d), model: <code>{d.model}</code> })}</li>)}
        </ul>
      </>}
      {following.length > 0 && <>
        <p className="small warn-text">{t("settings.model.follows")}</p>
        <ul className="small" data-testid="model-follows">
          {following.map((d) => <li key={d.deployment_id}>{rich("settings.model.followsRow", names(d))}</li>)}
        </ul>
      </>}
    </div>
  );
}

const names = (d: ModelFollower) => ({
  workflow: <Link to={`/workflows/${d.workflow_id}?publish=api`}>{d.workflow_name}</Link>, environment: d.environment, version: d.semver,
});
