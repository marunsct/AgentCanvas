/** Settings › Policies, under a policy that only warns at run start (every policy from before runs were checked does,
 * since the upgrade): since when, what blocking would refuse as things are now, and the button that makes it block.
 * Nothing blocks by itself. */
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { apiFetch } from "../api/client";
import type * as G from "../api/generated";
import { useT } from "../i18n";
import { formatDate } from "../i18n/format";

/** The preview of every policy that warns, asked once for the page (admins; `enabled`: there is one). */
export const useBlockingPreview = (enabled: boolean) => useQuery({
  queryKey: ["policies", "blocking-preview"], enabled, staleTime: 60_000,
  queryFn: () => apiFetch<G.PolicyPreviewOut>("/org/policies/blocking-preview"),
});

export function PolicyBlocking({ policy, preview, busy, onBlock }: {
  policy: G.PolicyOut; preview: ReturnType<typeof useBlockingPreview>; busy: boolean; onBlock: () => void;
}) {
  const t = useT();
  const mine = preview.data?.policies.find((p) => p.policy_id === policy.id);
  const more = mine ? mine.total - mine.refuses.length : 0;
  return (
    <div className="small" data-testid={`blocking-${policy.id}`}>
      <span className="muted">{t("policies.warnsSince", { date: formatDate(policy.runtime_since) })}</span>{" "}
      {policy.severity === "warning" ? t("policies.warningOnly") : (<>
        {preview.isPending && <span className="muted">{t("policies.previewing")}</span>}
        {preview.error && <span className="error-text" role="alert">{(preview.error as Error).message}</span>}
        {mine && (mine.total === 0
          ? t("policies.blockingNone", { checked: preview.data!.checked })
          : (<>
            {t("policies.blockingRefuses", { n: mine.total })}
            <ul>
              {mine.refuses.map((r) => (
                <li key={`${r.workflow_id}:${r.environment ?? ""}`}>
                  <Link to={`/workflows/${r.workflow_id}`}>{r.workflow_name}</Link>{" "}
                  <span className="muted">{r.project_name} · {r.environment ?? t("policies.draft")} · {r.message}</span>
                </li>
              ))}
              {more > 0 && <li className="muted">{t("policies.previewMore", { n: more })}</li>}
            </ul>
          </>))}
        {mine && !preview.data!.complete && <> {t("policies.previewPartial")}</>}{" "}
        <button type="button" className="link small" disabled={busy} onClick={onBlock}>{t("policies.block")}</button>
      </>)}
    </div>
  );
}
