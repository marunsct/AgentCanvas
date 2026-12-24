/** Inbox (M4-T4 UI): every pending approval/input across workflows; deciding resumes the run in the background. */
import { useQueryClient } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router";
import { apiFetch } from "../api/client";
import { type InboxItem, PROJECT_ID, useInbox, useWithdrawn } from "../api/queries";
import { can } from "../api/session";
import { useT } from "../i18n";
import { ReleaseRequestCard, usePendingReleases } from "../release/ApprovalSection";
import { DecisionCard } from "./DecisionCard";
import { ChooseItem, TogetherBar, useTogether } from "./Together";
import { WhoDecides } from "./WhoDecides";
import { NoticeOffer } from "../settings/YourNotices";
import { QueryStatus } from "../ui/QueryStatus";
import { PageHeader } from "../ui/PageHeader";
import { toast } from "../ui/dialog";
import { ago, exact } from "../ui/time";
import { useEffect, useRef, useState } from "react";
import { EmptyState } from "../ui/EmptyState";
import { Inbox } from "lucide-react";

const WEEK_MS = 7 * 24 * 3600 * 1000;
const WITHDRAWN_WHY = "The conversation moved on past these questions (its state was edited, it went back to an "
  + "earlier point, or a new message started it over), so they can no longer be answered.";

export function InboxPage() {
  const t = useT();
  const [params] = useSearchParams();
  const batch = params.get("batch"); // a bulk run's link: only its rows
  const inbox = useInbox(batch);
  const releases = usePendingReleases();
  // the last week's withdrawn items: a reviewer who saw one waiting (or follows a notification) learns what became of it
  const withdrawnQ = useWithdrawn();
  const since = Date.now() - WEEK_MS;
  const withdrawn = (withdrawnQ.data ?? []).filter((i) => Date.parse(i.decided_at ?? i.created_at) >= since);
  const [only, setOnly] = useState("");
  const names = [...new Map((inbox.data ?? []).filter((i) => i.workflow_id).map((i) => [i.workflow_id!, i.workflow_name ?? "Workflow"])).entries()];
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
  const decide = async (id: string, value: unknown) => {
    if (deciding.current.has(id)) return;
    mark(id, true);
    setErrors((all) => Object.fromEntries(Object.entries(all).filter(([k]) => k !== id)));
    try {
      await apiFetch(`/inbox/${id}/decision`, { method: "POST", json: { value } });
      drop(id);
      toast("Decided: the run continues");
      setTimeout(() => void qc.invalidateQueries({ queryKey: ["inbox"] }), 300);
    } catch (e) {
      setErrors((all) => ({ ...all, [id]: (e as Error).message }));
    } finally {
      mark(id, false);
    }
  };
  const stop = async (item: InboxItem) => {
    mark(item.id, true);
    try {
      await apiFetch(`/runs/${item.run_id}/cancel`, { method: "POST" });
      drop(item.id);
      toast("Stopped: the run's wait was cancelled");
    } catch (e) {
      setErrors((all) => ({ ...all, [item.id]: (e as Error).message }));
    } finally {
      mark(item.id, false);
    }
  };
  return (
    <div className="page">
      <PageHeader title="Inbox" description="Runs waiting for a person, in every project: an approval, an edit or an answer. Deciding resumes the run. Runs at a Wait step show here too; they continue on their own." />
      <QueryStatus q={inbox} what="the inbox" />
      <NoticeOffer />
      {gone && <p className="callout small" data-testid="inbox-gone">That item is no longer waiting: someone decided it, or it expired.</p>}
      {linkedWithdrawn && (
        <p className="callout small" data-testid="inbox-gone">That item was withdrawn: its conversation moved on past the question, so it can no longer be answered (below).</p>
      )}
      {(releases.data ?? []).length > 0 && (
        <section aria-labelledby="inbox-releases-title" data-testid="inbox-releases">
          <h2 id="inbox-releases-title">Releases waiting for approval</h2>
          <p className="small muted">A version waits to go live in an environment whose rule asks for approvals. Check the evidence, then approve or reject it.</p>
          <div className="inbox-list">
            {(releases.data ?? []).map((r) => <ReleaseRequestCard key={r.id} req={r} showWorkflow highlighted={r.id === linkedRelease} />)}
          </div>
        </section>
      )}
      {linkedRelease && releases.data && !releases.data.some((r) => r.id === linkedRelease) && (
        <p className="callout small" data-testid="inbox-release-gone">That release is no longer waiting: someone decided it, or it expired.</p>
      )}
      {inbox.data?.length === 0 && !(releases.data ?? []).length && (
        <EmptyState icon={Inbox} title="Nothing is waiting for you" testId="inbox-empty">
          When a run pauses for an approval or an answer, it shows here for anyone with the reviewer role.
        </EmptyState>
      )}
      {names.length > 1 && (
        <div className="row gap list-tools">
          <select aria-label="filter by workflow" value={only} onChange={(e) => setOnly(e.target.value)}>
            <option value="">Every workflow ({inbox.data!.length})</option>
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
      <TogetherBar together={together} />
      <div className="inbox-list">
        {shown.map((item) => (
          <article key={item.id} id={`inbox-${item.id}`} className={item.id === linked ? "inbox-item linked" : "inbox-item"}
            data-testid="inbox-item" aria-current={item.id === linked ? "true" : undefined}>
            <header className="row gap">
              <ChooseItem item={item} together={together} />
              {item.workflow_id ? <Link to={`/workflows/${item.workflow_id}`}>{item.workflow_name}</Link> : <span>A deleted workflow</span>}
              {item.batch_row != null && <span className="badge" data-testid="inbox-row">{t("inbox.together.row", { n: item.batch_row, file: item.batch_name ?? "" })}</span>}
              {item.project_id && item.project_id !== PROJECT_ID && (
                <span className="badge" data-testid="inbox-project" title="The Inbox shows every project; opening it switches to this one">
                  {item.project_name}</span>
              )}
              <small className="muted">
                at <b>{item.node_label ?? "a step"}</b> · <span title={exact(item.created_at)}>{ago(item.created_at)}</span>
                {item.workflow_id && <> · <Link to={`/workflows/${item.workflow_id}?thread=${item.thread_id}`}>see the run</Link></>}
              </small>
            </header>
            <WhoDecides item={item} />
            <DecisionCard intr={item}
              busy={busy.has(item.id) || (item.kind !== "timer"
                && (item.may_decide === false || (item.may_decide == null && !can("reviewer"))))}
              onDecide={(value) => void decide(item.id, value)}
              onStop={item.kind === "timer" && can("builder") ? () => void stop(item) : undefined} />
            {errors[item.id] && <p className="error-text" role="alert">Could not decide: {errors[item.id]}</p>}
          </article>
        ))}
      </div>
      {withdrawn.length > 0 && (
        <section className="inbox-withdrawn" aria-labelledby="inbox-withdrawn-title" data-testid="inbox-withdrawn">
          <h2 id="inbox-withdrawn-title">Withdrawn</h2>
          <p className="small muted">{WITHDRAWN_WHY} Shown for a week.</p>
          <div className="inbox-list">
            {withdrawn.map((item) => (
              <article key={item.id} id={`inbox-${item.id}`} className={item.id === linked ? "inbox-item withdrawn linked" : "inbox-item withdrawn"}
                data-testid="inbox-withdrawn-item" aria-current={item.id === linked ? "true" : undefined}>
                <header className="row gap">
                  {item.workflow_id ? <Link to={`/workflows/${item.workflow_id}`}>{item.workflow_name}</Link> : <span>A deleted workflow</span>}
                  <span className="badge">Withdrawn</span>
                  <small className="muted">
                    at <b>{item.node_label ?? "a step"}</b> · asked <span title={exact(item.created_at)}>{ago(item.created_at)}</span>
                    {item.decided_at && <> · withdrawn <span title={exact(item.decided_at)}>{ago(item.decided_at)}</span></>}
                    {item.workflow_id && <> · <Link to={`/workflows/${item.workflow_id}?thread=${item.thread_id}`}>see the conversation</Link></>}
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
