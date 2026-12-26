/** Inbox (M4-T4 UI): every pending approval/input across workflows; deciding resumes the run in the background. */
import { useQueryClient } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router";
import { apiFetch } from "../api/client";
import { type InboxItem, PROJECT_ID, useInbox, useWithdrawn } from "../api/queries";
import { can } from "../api/session";
import { rich, useT } from "../i18n";
import { ReleaseRequestCard, usePendingReleases } from "../release/ApprovalSection";
import { FailedAfterDecision, useAfterDecision } from "./AfterDecision";
import { DecisionCard } from "./DecisionCard";
import { ChooseItem, TogetherBar, useTogether } from "./Together";
import { WhoDecides } from "./WhoDecides";
import { NoticeOffer } from "../settings/YourNotices";
import { errorText, QueryStatus } from "../ui/QueryStatus";
import { PageHeader } from "../ui/PageHeader";
import { toast } from "../ui/dialog";
import { ago, exact } from "../ui/time";
import { useEffect, useRef, useState } from "react";
import { EmptyState } from "../ui/EmptyState";
import { Inbox } from "lucide-react";

const WEEK_MS = 7 * 24 * 3600 * 1000;
const Ago = ({ at }: { at: string }) => <span title={exact(at)}>{ago(at)}</span>;

export function InboxPage() {
  const t = useT();
  const [params, setParams] = useSearchParams();
  const batch = params.get("batch"); // a bulk run's link: only its rows
  const inbox = useInbox(batch);
  const releases = usePendingReleases();
  // the last week's withdrawn items: a reviewer who saw one waiting (or follows a notification) learns what became of it
  const withdrawnQ = useWithdrawn();
  const since = Date.now() - WEEK_MS;
  const withdrawn = (withdrawnQ.data ?? []).filter((i) => Date.parse(i.decided_at ?? i.created_at) >= since);
  const only = params.get("workflow") ?? ""; // in the address: a reload, or Back from the run, keeps it
  const setOnly = (id: string) => setParams((p) => {
    if (id) p.set("workflow", id);
    else p.delete("workflow");
    return p;
  }, { replace: true });
  const names = [...new Map((inbox.data ?? []).filter((i) => i.workflow_id).map((i) => [i.workflow_id!, i.workflow_name ?? t("inbox.workflow")])).entries()];
  const shown = (inbox.data ?? []).filter((i) => !only || i.workflow_id === only);
  // a notification's link names the item: it is shown first in view, or said to be gone
  const linked = params.get("item");
  const linkedRelease = params.get("release");
  useEffect(() => {
    if (linkedRelease && releases.data?.some((r) => r.id === linkedRelease)) document.getElementById(`release-${linkedRelease}`)?.scrollIntoView?.({ block: "center" });
  }, [linkedRelease, releases.data]);
  const linkedWithdrawn = Boolean(linked && withdrawn.some((i) => i.id === linked));
  const gone = Boolean(linked && inbox.data && !withdrawnQ.isPending && !inbox.data.some((i) => i.id === linked) && !linkedWithdrawn);
  useEffect(() => {
    if (linked && (inbox.data?.some((i) => i.id === linked) || linkedWithdrawn)) document.getElementById(`inbox-${linked}`)?.scrollIntoView?.({ block: "center" });
  }, [linked, inbox.data, linkedWithdrawn]);
  const qc = useQueryClient();
  // per item: a decided item used to stay clickable until the list reloaded (a second click: a 409), one decision
  // in flight disabled every card, and one failure was shown under all of them
  const deciding = useRef(new Set<string>());
  const [busy, setBusy] = useState<ReadonlySet<string>>(new Set());
  const [errors, setErrors] = useState<Record<string, string>>({});
  const mark = (id: string, on: boolean) => {
    if (on) deciding.current.add(id);
    else deciding.current.delete(id);
    setBusy(new Set(deciding.current));
  };
  const drop = (id: string) => {
    for (const key of [["inbox"], ["inbox", "batch", batch]]) qc.setQueryData<InboxItem[]>(key, (items) => items?.filter((i) => i.id !== id));
  };
  const together = useTogether(shown, (why) => setErrors((all) => ({ ...all, ...why })));
  const after = useAfterDecision();
  const decide = async (item: InboxItem, value: unknown) => {
    const { id } = item;
    if (deciding.current.has(id)) return;
    mark(id, true);
    setErrors((all) => Object.fromEntries(Object.entries(all).filter(([k]) => k !== id)));
    try {
      const on = await apiFetch<{ run_id?: string } | undefined>(`/inbox/${id}/decision`, { method: "POST", json: { value } });
      after.follow(item, on?.run_id);
      drop(id);
      toast(t("inbox.decided"));
      setTimeout(() => void qc.invalidateQueries({ queryKey: ["inbox"] }), 300);
    } catch (e) {
      setErrors((all) => ({ ...all, [id]: errorText(e) }));
    } finally {
      mark(id, false);
    }
  };
  const stop = async (item: InboxItem) => {
    mark(item.id, true);
    try {
      await apiFetch(`/runs/${item.run_id}/cancel`, { method: "POST" });
      drop(item.id);
      toast(t("inbox.stopped"));
    } catch (e) {
      setErrors((all) => ({ ...all, [item.id]: errorText(e) }));
    } finally {
      mark(item.id, false);
    }
  };
  return (
    <div className="page">
      <PageHeader title={t("inbox.title")} description={t("inbox.intro")} />
      <QueryStatus q={inbox} what={t("inbox.what")} />
      <NoticeOffer />
      {gone && <p className="callout small" data-testid="inbox-gone">{t("inbox.gone")}</p>}
      {linkedWithdrawn && (
        <p className="callout small" data-testid="inbox-gone">{t("inbox.goneWithdrawn")}</p>
      )}
      {(releases.data ?? []).length > 0 && (
        <section aria-labelledby="inbox-releases-title" data-testid="inbox-releases">
          <h2 id="inbox-releases-title">{t("inbox.releases.title")}</h2>
          <p className="small muted">{t("inbox.releases.how")}</p>
          <div className="inbox-list">
            {(releases.data ?? []).map((r) => <ReleaseRequestCard key={r.id} req={r} showWorkflow highlighted={r.id === linkedRelease} />)}
          </div>
        </section>
      )}
      {linkedRelease && releases.data && !releases.data.some((r) => r.id === linkedRelease) && (
        <p className="callout small" data-testid="inbox-release-gone">{t("inbox.releases.gone")}</p>
      )}
      {inbox.data?.length === 0 && !(releases.data ?? []).length && (
        <EmptyState icon={Inbox} title={t("inbox.empty.title")} testId="inbox-empty">
          {t("inbox.empty.text")}
        </EmptyState>
      )}
      {names.length > 1 && (
        <div className="row gap list-tools">
          <select aria-label={t("inbox.filter")} value={only} onChange={(e) => setOnly(e.target.value)}>
            <option value="">{t("inbox.filterAll", { n: inbox.data!.length })}</option>
            {names.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
          </select>
        </div>
      )}
      {batch && inbox.data && (
        <p className="callout small" data-testid="inbox-batch">
          {inbox.data.length ? t("inbox.batch.only", { n: inbox.data.length, file: inbox.data[0].batch_name ?? "" }) : t("inbox.batch.none")}{" "}
          <Link to="/inbox">{t("inbox.batch.all")}</Link>
        </p>
      )}
      <FailedAfterDecision after={after} />
      <TogetherBar together={together} />
      <div className="inbox-list">
        {shown.map((item) => (
          <article key={item.id} id={`inbox-${item.id}`} className={item.id === linked ? "inbox-item linked" : "inbox-item"}
            data-testid="inbox-item" aria-current={item.id === linked ? "true" : undefined}>
            <header className="row gap">
              <ChooseItem item={item} together={together} />
              {item.workflow_id ? <Link to={`/workflows/${item.workflow_id}`}>{item.workflow_name}</Link> : <span>{t("inbox.deletedWorkflow")}</span>}
              {item.batch_row != null && <span className="badge" data-testid="inbox-row">{t("inbox.together.row", { n: item.batch_row, file: item.batch_name ?? "" })}</span>}
              {item.project_id && item.project_id !== PROJECT_ID && (
                <span className="badge" data-testid="inbox-project" title={t("inbox.otherProject")}>
                  {item.project_name}</span>
              )}
              {item.preview && (
                <span className="badge" data-testid="inbox-preview" title={t("inbox.previewWhy")}>
                  {t("inbox.preview")}</span>
              )}
              <small className="muted">
                {rich("inbox.at", { step: <b>{item.node_label ?? t("inbox.aStep")}</b>, when: <Ago at={item.created_at} /> })}
                {item.workflow_id && <> · <Link to={`/workflows/${item.workflow_id}?side=run&thread=${item.thread_id}`}>{t("inbox.seeRun")}</Link></>}
              </small>
            </header>
            <WhoDecides item={item} />
            <DecisionCard intr={item}
              busy={busy.has(item.id) || (item.kind !== "timer"
                && (item.may_decide === false || (item.may_decide == null && !can("reviewer"))))}
              onDecide={(value) => void decide(item, value)}
              onStop={item.kind === "timer" && can("builder") ? () => void stop(item) : undefined} />
            {errors[item.id] && <p className="error-text" role="alert">{t("inbox.decideFailed", { why: errors[item.id] })}</p>}
          </article>
        ))}
      </div>
      {withdrawn.length > 0 && (
        <section className="inbox-withdrawn" aria-labelledby="inbox-withdrawn-title" data-testid="inbox-withdrawn">
          <h2 id="inbox-withdrawn-title">{t("inbox.withdrawn.title")}</h2>
          <p className="small muted">{t("inbox.withdrawn.why")}</p>
          <div className="inbox-list">
            {withdrawn.map((item) => (
              <article key={item.id} id={`inbox-${item.id}`} className={item.id === linked ? "inbox-item withdrawn linked" : "inbox-item withdrawn"}
                data-testid="inbox-withdrawn-item" aria-current={item.id === linked ? "true" : undefined}>
                <header className="row gap">
                  {item.workflow_id ? <Link to={`/workflows/${item.workflow_id}`}>{item.workflow_name}</Link> : <span>{t("inbox.deletedWorkflow")}</span>}
                  <span className="badge">{t("inbox.withdrawn.title")}</span>
                  <small className="muted">
                    {rich("inbox.asked", { step: <b>{item.node_label ?? t("inbox.aStep")}</b>, when: <Ago at={item.created_at} /> })}
                    {item.decided_at && <> · {rich("inbox.withdrawnWhen", { when: <Ago at={item.decided_at} /> })}</>}
                    {item.workflow_id && <> · <Link to={`/workflows/${item.workflow_id}?thread=${item.thread_id}`}>{t("inbox.seeConversation")}</Link></>}
                  </small>
                </header>
              </article>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
