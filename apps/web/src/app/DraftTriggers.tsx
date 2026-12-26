/** Settings › Policies › Triggers that run a draft (N1): the organisation's triggers that name no environment, so what
 * they run went past release gates, approvals and the policies of an environment. Each is bound with one button; the
 * setting that allows, limits or stops them is in Limits and policies. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";
import { apiFetch } from "../api/client";
import type { DraftTriggerOut } from "../api/generated";
import { useCan, usePermission } from "../api/session";
import { useT } from "../i18n";
import { QueryStatus } from "../ui/QueryStatus";

export function DraftTriggers() {
  const t = useT();
  const qc = useQueryClient();
  const orgBuilds = usePermission("workflow.edit");
  const canBind = useCan("builder") || orgBuilds; // the triggers are of any project: the API checks each
  const q = useQuery({ queryKey: ["draft-triggers"], queryFn: () => apiFetch<DraftTriggerOut[]>("/org/draft-triggers") });
  const bind = useMutation({
    mutationFn: ({ id, environment }: { id: string; environment: string }) =>
      apiFetch(`/triggers/${id}`, { method: "PATCH", json: { environment } }),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ["draft-triggers"] }); void qc.invalidateQueries({ queryKey: ["triggers"] }); },
  });
  return (
    <section aria-label={t("draftTriggers.title")} data-testid="draft-triggers">
      <h3>{t("draftTriggers.title")}</h3>
      <p className="muted small">{t("draftTriggers.about")}</p>
      <QueryStatus q={q} what={t("draftTriggers.title")} />
      {bind.error && <p className="error-text" role="alert">{(bind.error as Error).message}</p>}
      {q.data?.length === 0 && <p className="muted small">{t("draftTriggers.none")}</p>}
      {!!q.data?.length && (
        <table className="table">
          <thead><tr><th>{t("draftTriggers.workflow")}</th><th>{t("draftTriggers.trigger")}</th><th>{t("draftTriggers.bind")}</th></tr></thead>
          <tbody>
            {q.data.map((x) => (
              <tr key={x.id}>
                <td><Link to={`/workflows/${x.workflow_id}`}>{x.workflow_name}</Link> <span className="muted small">{x.project_name}</span></td>
                <td>{x.kind}{!x.enabled && <span className="badge">{t("draftTriggers.off")}</span>}</td>
                <td className="row gap">
                  {x.environments.length === 0 && <span className="muted small">{t("draftTriggers.publishFirst")}</span>}
                  {!canBind && x.environments.length > 0 && <span className="muted small">{t("draftTriggers.askBuilder")}</span>}
                  {canBind && x.environments.map((e) => (
                    <button key={e.environment} type="button" className="small" disabled={bind.isPending}
                      onClick={() => bind.mutate({ id: x.id, environment: e.environment })}>
                      {t("triggers.bind", { environment: e.environment, version: e.semver })}
                    </button>
                  ))}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
