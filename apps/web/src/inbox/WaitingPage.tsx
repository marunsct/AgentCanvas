/** Waiting for me: the decisions a workflow's step names the signed-in person for. It is the Inbox of someone who only
 * runs apps; the API gives them exactly these and nothing of the run behind one (`/v1/waiting`), so nothing here links
 * to a workflow, a run or a project. */
import { useQueryClient } from "@tanstack/react-query";
import { Inbox } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router";
import { apiFetch } from "../api/client";
import type { WaitingItem } from "../api/generated";
import { useWaiting } from "../api/queries";
import { rich, useT } from "../i18n";
import { toast } from "../ui/dialog";
import { EmptyState } from "../ui/EmptyState";
import { PageHeader } from "../ui/PageHeader";
import { errorText, QueryStatus } from "../ui/QueryStatus";
import { ago, exact } from "../ui/time";
import { DecisionCard } from "./DecisionCard";

export function WaitingPage() {
  const t = useT();
  const qc = useQueryClient();
  const [params] = useSearchParams();
  const linked = params.get("item"); // a notice's link names the item
  const q = useWaiting();
  const items = q.data ?? [];
  const deciding = useRef(new Set<string>()); // what a second click must not send again
  const [busy, setBusy] = useState<ReadonlySet<string>>(new Set());
  const [errors, setErrors] = useState<Record<string, string>>({});
  const here = Boolean(linked && q.data?.some((i) => i.id === linked));
  // said only of an item that was not there when the page opened: one decided here a moment ago is no surprise
  const [gone, setGone] = useState<boolean | null>(null);
  if (gone === null && q.data) setGone(Boolean(linked) && !here);
  useEffect(() => {
    if (here) document.getElementById(`waiting-${linked}`)?.scrollIntoView?.({ block: "center" });
  }, [here, linked]);
  const mark = (id: string, on: boolean) => {
    if (on) deciding.current.add(id);
    else deciding.current.delete(id);
    setBusy(new Set(deciding.current));
  };
  const decide = async (id: string, value: unknown) => {
    if (deciding.current.has(id)) return;
    mark(id, true);
    setErrors((all) => Object.fromEntries(Object.entries(all).filter(([k]) => k !== id)));
    try {
      await apiFetch(`/waiting/${encodeURIComponent(id)}/decision`, { method: "POST", json: { value } });
      qc.setQueryData<WaitingItem[]>(["waiting"], (all) => all?.filter((i) => i.id !== id));
      toast(t("inbox.decided"));
    } catch (e) {
      setErrors((all) => ({ ...all, [id]: errorText(e) }));
    } finally {
      mark(id, false);
    }
  };
  return (
    <div className="page" data-testid="waiting-page">
      <PageHeader title={t("nav.waiting")} description={t("inbox.mine.intro")} />
      <QueryStatus q={q} what={t("inbox.mine.what")} />
      {gone && <p className="callout small" data-testid="waiting-gone">{t("inbox.mine.gone")}</p>}
      {q.data?.length === 0 && (
        <EmptyState icon={Inbox} title={t("inbox.empty.title")} testId="waiting-empty">{t("inbox.mine.empty")}</EmptyState>
      )}
      <div className="inbox-list">
        {items.map((item) => (
          <article key={item.id} id={`waiting-${item.id}`} className={item.id === linked ? "inbox-item linked" : "inbox-item"}
            data-testid="waiting-item" aria-current={item.id === linked ? "true" : undefined}>
            <header className="row gap">
              <b>{item.title}</b>
              {item.preview && <span className="badge" title={t("inbox.previewWhy")}>{t("inbox.preview")}</span>}
              <small className="muted">
                {rich("inbox.at", { step: <b>{item.step ?? t("inbox.aStep")}</b>, when: <span title={exact(item.created_at)}>{ago(item.created_at)}</span> })}
              </small>
            </header>
            <DecisionCard intr={item} busy={busy.has(item.id)} onDecide={(value) => void decide(item.id, value)} />
            {errors[item.id] && <p className="error-text" role="alert">{t("inbox.decideFailed", { why: errors[item.id] })}</p>}
          </article>
        ))}
      </div>
    </div>
  );
}
