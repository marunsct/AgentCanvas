/** Deciding several waiting items at once (N7): choose the approvals of one step, read what will happen, decide them
 * together, and see what became of each. The server checks each item on its own; one it refuses keeps waiting, with
 * the reason on it. */
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiFetch } from "../api/client";
import type { DecidedTogether } from "../api/generated";
import type { InboxItem } from "../api/queries";
import { useT } from "../i18n";
import { confirmDialog } from "../ui/dialog";
import { errorText } from "../ui/QueryStatus";
import { fieldLabel, isEmpty, isFields } from "./value";

export const MAX_TOGETHER = 50; // as the server's

/** Items decided together: approvals of the same step of the same workflow. */
export const groupOf = (i: InboxItem): string | null =>
  (i.kind === "approval" || i.kind === "tool_approval") && i.workflow_id && i.may_decide !== false
    ? `${i.workflow_id} ${i.kind} ${i.canvas_node_id}` : null;

/** What an item asks, in one line, to tell it from the others. */
export function inOneLine(item: InboxItem, max = 120): string {
  const p = item.payload as Record<string, unknown> | null;
  const asked = item.kind === "tool_approval"
    ? ((p?.action_requests as { name: string; args: unknown }[] | undefined) ?? []).map((r) => `${r.name}: ${line(r.args)}`).join("; ")
    : line(p?.value);
  return asked.length > max ? `${asked.slice(0, max - 1)}…` : asked;
}

function line(v: unknown): string {
  if (isEmpty(v)) return "";
  if (Array.isArray(v)) return v.map(line).filter(Boolean).join(", ");
  if (isFields(v)) return Object.entries(v).filter(([, x]) => !isEmpty(x)).map(([k, x]) => `${fieldLabel(k)}: ${line(x)}`).join(", ");
  return String(v).replace(/\*\*|__|`/g, "").replace(/\s+/g, " ").trim();
}

interface Done { decided: number; decision: "approve" | "reject"; refused: { item: InboxItem; why: string }[] }

export function useTogether(items: InboxItem[], onRefused: (errors: Record<string, string>) => void) {
  const qc = useQueryClient();
  const [ids, setIds] = useState<ReadonlySet<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<Done | null>(null);
  const chosen = items.filter((i) => ids.has(i.id)); // one decided meanwhile by someone else drops out
  const group = chosen.length ? groupOf(chosen[0]) : null;
  const alike = items.filter((i) => group !== null && groupOf(i) === group);
  const size = new Map<string, number>();
  for (const i of items) { const g = groupOf(i); if (g) size.set(g, (size.get(g) ?? 0) + 1); }
  const pick = (next: Iterable<string>) => { setIds(new Set([...next].slice(0, MAX_TOGETHER))); setDone(null); setError(null); };
  const send = async (decision: "approve" | "reject") => {
    setBusy(true); setError(null);
    try {
      const out = await apiFetch<DecidedTogether>(`/workflows/${chosen[0].workflow_id}/inbox/decisions`, {
        method: "POST", json: { interrupt_ids: chosen.map((i) => i.id), decision },
      });
      const ok = new Set(out.results.filter((r) => r.ok).map((r) => r.id));
      const why = Object.fromEntries(out.results.filter((r) => !r.ok).map((r) => [r.id, r.error ?? ""]));
      qc.setQueriesData<InboxItem[]>({ queryKey: ["inbox"], predicate: (q) => q.queryKey[1] !== "withdrawn" && Array.isArray(q.state.data) },
        (all) => all?.filter((i) => !ok.has(i.id)));
      setDone({ decided: out.decided, decision, refused: chosen.filter((i) => i.id in why).map((item) => ({ item, why: why[item.id] })) });
      onRefused(why);
      setIds(new Set());
      setTimeout(() => void qc.invalidateQueries({ queryKey: ["inbox"] }), 300);
    } catch (e) { setError(errorText(e)); } finally { setBusy(false); }
  };
  return {
    chosen, alike, busy, error, done, send,
    /** whether an item has others it can be decided with, and whether it can join the ones chosen now */
    offers: (i: InboxItem) => (size.get(groupOf(i) ?? "") ?? 0) > 1,
    fits: (i: InboxItem) => !busy && (group === null || groupOf(i) === group) && (ids.has(i.id) || chosen.length < MAX_TOGETHER),
    has: (i: InboxItem) => ids.has(i.id),
    toggle: (i: InboxItem) => pick(ids.has(i.id) ? chosen.filter((c) => c.id !== i.id).map((c) => c.id) : [...chosen.map((c) => c.id), i.id]),
    all: () => pick(alike.map((i) => i.id)),
    clear: () => pick([]),
  };
}

type Together = ReturnType<typeof useTogether>;

/** What to call an item in a list: its row of a bulk run, and what it asks. */
function ItemLine({ item }: { item: InboxItem }) {
  const t = useT();
  const asked = inOneLine(item);
  return <>{item.batch_row != null && <b>{t("inbox.together.row", { n: item.batch_row, file: item.batch_name ?? "" })} </b>}{asked || t("inbox.value.empty")}</>;
}

export function ChooseItem({ item, together }: { item: InboxItem; together: Together }) {
  const t = useT();
  if (!together.offers(item)) return null;
  const fits = together.fits(item);
  return (
    <input type="checkbox" className="inbox-choose" checked={together.has(item)} disabled={!fits} onChange={() => together.toggle(item)}
      aria-label={t("inbox.together.choose", { what: inOneLine(item, 60) || (item.node_label ?? "") })}
      title={fits ? undefined : t("inbox.together.otherStep")} />
  );
}

export function TogetherBar({ together }: { together: Together }) {
  const t = useT();
  const { chosen, alike, busy, done } = together;
  const n = chosen.length;
  const ask = async (decision: "approve" | "reject") => {
    const yes = decision === "approve";
    const ok = await confirmDialog({
      title: yes ? t("inbox.together.approveTitle", { n }) : t("inbox.together.rejectTitle", { n }),
      body: (
        <>
          <p>{yes ? t("inbox.together.approveBody", { n, step: chosen[0].node_label ?? "", workflow: chosen[0].workflow_name ?? "" })
            : t("inbox.together.rejectBody", { n, step: chosen[0].node_label ?? "", workflow: chosen[0].workflow_name ?? "" })}</p>
          <ul className="inbox-together-list" data-testid="together-summary">{chosen.map((i) => <li key={i.id}><ItemLine item={i} /></li>)}</ul>
        </>
      ),
      confirm: yes ? t("inbox.together.approve", { n }) : t("inbox.together.reject", { n }), cancel: t("common.cancel"), danger: !yes,
    });
    if (ok) await together.send(decision);
  };
  return (
    <>
      {n > 0 && (
        <div className="inbox-together" role="group" aria-label={t("inbox.together.label")} data-testid="inbox-together">
          <span aria-live="polite">{t("inbox.together.chosen", { n, step: chosen[0].node_label ?? "" })}</span>
          {alike.length > n && n < MAX_TOGETHER && (
            <button type="button" className="link small" disabled={busy} onClick={together.all}>
              {t("inbox.together.all", { n: Math.min(alike.length, MAX_TOGETHER) })}
            </button>
          )}
          <span className="spacer" />
          <button type="button" className="primary" disabled={busy} onClick={() => void ask("approve")}>{t("inbox.together.approve", { n })}</button>
          <button type="button" disabled={busy} onClick={() => void ask("reject")}>{t("inbox.together.reject", { n })}</button>
          <button type="button" className="link small" disabled={busy} onClick={together.clear}>{t("inbox.together.clear")}</button>
        </div>
      )}
      {together.error && <p className="error-text" role="alert">{t("inbox.together.failed", { why: together.error })}</p>}
      {done && (
        <div className={done.refused.length ? "callout warn" : "callout"} role="status" data-testid="together-result">
          <p>{done.decision === "approve" ? t("inbox.together.approved", { n: done.decided }) : t("inbox.together.rejected", { n: done.decided })}
            {done.refused.length > 0 && <> {t("inbox.together.refused", { n: done.refused.length })}</>}</p>
          {done.refused.length > 0 && <ul className="inbox-together-list">{done.refused.map(({ item, why }) => <li key={item.id}><ItemLine item={item} />{" — "}{why}</li>)}</ul>}
        </div>
      )}
    </>
  );
}
