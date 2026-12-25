/** The questions runs searched a knowledge base for and found nothing: what to add to it. Read when it is opened. */
import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { apiFetch } from "../api/client";
import type { Unanswered as Question } from "../api/generated";
import { t } from "../i18n";
import { confirmDialog } from "../ui/dialog";
import { QueryStatus } from "../ui/QueryStatus";
import { ago, exact } from "../ui/time";

const DAYS = [7, 30, 90, 365];

export function Unanswered({ kbId, base, builder }: { kbId: string; base: string; builder: boolean }) {
  const [open, setOpen] = useState(false);
  const [days, setDays] = useState(30);
  const asked = useQuery({
    queryKey: ["knowledge", "unanswered", kbId, days], enabled: open,
    queryFn: () => apiFetch<Question[]>(`${base}/unanswered?days=${days}`),
  });
  const clear = useMutation({
    mutationFn: () => apiFetch(`${base}/unanswered`, { method: "DELETE" }),
    onSuccess: () => void asked.refetch(),
  });
  const ask = async () => {
    const yes = await confirmDialog({
      title: t("knowledge.unanswered.clearAsk"), body: t("knowledge.unanswered.clearBody"), confirm: t("knowledge.unanswered.clear"), danger: true,
    });
    if (yes) clear.mutate();
  };
  return (
    <details className="kb-add" open={open} onToggle={(e) => setOpen(e.currentTarget.open)} data-testid="kb-unanswered">
      <summary>{t("knowledge.unanswered.title")}</summary>
      <p className="muted small">{t("knowledge.unanswered.how")}</p>
      <div className="row gap wrap small">
        <select aria-label={t("knowledge.unanswered.period")} value={days} onChange={(e) => setDays(Number(e.target.value))}>
          {DAYS.map((n) => <option key={n} value={n}>{t("knowledge.unanswered.days", { n })}</option>)}
        </select>
        {builder && !!asked.data?.length && <button type="button" disabled={clear.isPending} onClick={() => void ask()}>{t("knowledge.unanswered.clear")}</button>}
      </div>
      {clear.isError && <p className="error-box" role="alert">{clear.error.message}</p>}
      {open && <QueryStatus q={asked} what={t("knowledge.unanswered.what")} />}
      {asked.data?.length === 0 && <p className="muted small">{t("knowledge.unanswered.none")}</p>}
      {!!asked.data?.length && (
        <table className="memory-table">
          <thead><tr><th>{t("knowledge.unanswered.question")}</th><th>{t("knowledge.unanswered.runs")}</th><th>{t("knowledge.unanswered.last")}</th></tr></thead>
          <tbody>
            {asked.data.map((q) => (
              <tr key={q.query}><td>{q.query}</td><td>{q.count}</td><td className="muted small" title={exact(q.last_at)}>{ago(q.last_at)}</td></tr>
            ))}
          </tbody>
        </table>
      )}
    </details>
  );
}
