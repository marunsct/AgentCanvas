/** What became of the runs decided here: a decision was answered "the run continues", and a reply that then could not
 * be sent looked sent to the person who approved it. The runs are followed for a while; one that fails is said here. */
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { apiFetch } from "../api/client";
import type { InboxItem } from "../api/queries";
import { rich, useT } from "../i18n";
import { ErrorFix } from "../run/RunError";

const EVERY_MS = 2_000;
const FOLLOW_MS = 3 * 60_000;

export interface Failed { item: InboxItem; run: string; error: string }

export function useAfterDecision() {
  const [failed, setFailed] = useState<Failed[]>([]);
  const waits = useRef(new Set<ReturnType<typeof setTimeout>>());
  useEffect(() => {
    const all = waits.current;
    return () => { for (const w of all) clearTimeout(w); };
  }, []);
  const follow = (item: InboxItem, run: string | undefined) => {
    if (!run) return;
    const until = Date.now() + FOLLOW_MS;
    const look = async () => {
      try {
        const r = await apiFetch<{ status: string; error: string | null }>(`/runs/${run}`);
        if (r.status === "error") setFailed((all) => [...all.filter((f) => f.run !== run), { item, run, error: r.error ?? "" }]);
        if (r.status !== "running") return;
      } catch { return; } // not theirs to read, or the connection is gone: the Inbox says that itself
      if (Date.now() < until) later();
    };
    const later = () => {
      const w = setTimeout(() => { waits.current.delete(w); void look(); }, EVERY_MS);
      waits.current.add(w);
    };
    later();
  };
  return { failed, follow, dismiss: (run: string) => setFailed((all) => all.filter((f) => f.run !== run)) };
}

export function FailedAfterDecision({ after }: { after: ReturnType<typeof useAfterDecision> }) {
  const t = useT();
  return after.failed.map(({ item, run, error }) => (
    <div key={run} className="callout warn boxed" role="alert" data-testid="inbox-then-failed">
      <p>{rich("inbox.thenFailed", { workflow: <b>{item.workflow_name ?? t("inbox.workflow")}</b>, step: <b>{item.node_label ?? t("inbox.aStep")}</b> })}</p>
      {error && <p className="error-text">{error}</p>}
      <ErrorFix message={error} />
      <p className="row gap">
        {item.workflow_id && <Link to={`/workflows/${item.workflow_id}?side=run&thread=${item.thread_id}`}>{t("inbox.seeRun")}</Link>}
        <button type="button" className="link small" onClick={() => after.dismiss(run)}>{t("inbox.thenFailedClose")}</button>
      </p>
    </div>
  ));
}
