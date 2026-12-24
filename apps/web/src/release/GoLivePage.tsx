/** Go live on a page of its own (/workflows/:id/go-live, LAST-H): the checklist and everything of the Publish drawer,
 * without the canvas behind them, for someone who set up a job with a wizard or keeps an eye on what is live. It is
 * the drawer's own panel and tabs over the same open workflow (the editor's store), so an edit a fix makes is saved
 * as in the editor. Only looking at a step, a test or a run leads into the editor. */
import { useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { useEditor } from "../editor/store";
import { type PublishTab, useUi } from "../editor/ui";
import { useT } from "../i18n";
import { PageHeader } from "../ui/PageHeader";
import { GoLive } from "./GoLive";
import { PUBLISH_TABS, PublishTabs } from "./PublishDrawer";

export function GoLivePage() {
  const t = useT();
  const { id } = useParams();
  const [params] = useSearchParams();
  const wf = useEditor((s) => s.wf);
  const unsaved = useEditor((s) => s.unsaved ?? s.retrying);
  const tab = useUi((s) => s.publish);
  const [error, setError] = useState<string | null>(null);
/* oxlint-disable react-hooks/exhaustive-deps -- runs when the workflow changes, not with the address's other parts */
  useEffect(() => {
    if (!id) return;
    let current = true;
    setError(null);
    useEditor.getState().reset(); // sends what another workflow still had to save, as opening one in the editor does
    const asked = params.get("publish") as PublishTab | null;
    useUi.getState().setPublish(asked && PUBLISH_TABS.includes(asked) ? asked : "api");
    useEditor.getState().load(id).catch((e: Error) => { if (current) setError(e.message); });
    return () => { current = false; useUi.getState().setPublish(null); }; // the editor opens without its drawer
  }, [id]);
/* oxlint-enable react-hooks/exhaustive-deps */
  if (error) return <div className="page"><p className="error-text" role="alert">{t("goLive.page.failed", { why: error })}</p><Link to="/">{t("goLive.page.back")}</Link></div>;
  if (!id || wf?.id !== id) return <div className="page muted" role="status">{t("common.loading")}</div>;
  return (
    <div className="page go-live-page" data-testid="go-live-page">
      <PageHeader title={wf.name} description={t("goLive.page.intro")} actions={<Link className="button" to={`/workflows/${id}`}>{t("wizard.openWorkflow")}</Link>} />
      {unsaved && <p className="error-text" role="alert">{t("goLive.page.unsaved", { why: unsaved })}</p>}
      <GoLive wfId={id} outside />
      <PublishTabs wfId={id} name={wf.name} tab={tab ?? "api"} />
    </div>
  );
}
